"""Atomic job claims and fencing, shared by HTTP dispatch and restart recovery."""
from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal
from uuid import uuid4

from sqlalchemy import extract, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.session import get_db_session
from backend.models.schemas import GenerationJob as Job, ProjectTokenReservation as Reservation

if TYPE_CHECKING:
    from backend.services.progress_service import GenerationProgress


class LeaseLost(Exception):
    """The worker must discard its result, including failure and cancellation."""


def _now(db: AsyncSession):
    # Avoid comparing clocks on different hosts. PostgreSQL now() freezes at BEGIN.
    if db.get_bind().dialect.name == "sqlite":
        return (func.julianday("now") - 2440587.5) * 86400
    return extract("epoch", func.clock_timestamp())


@dataclass
class Lease:
    operation_id: str
    project_id: str
    user_id: int
    token_type: Literal["generation", "edit"]
    wizard: dict
    lease_id: str
    attempts: int
    checkpoint: bytes | None
    progress: GenerationProgress | None = None

    async def fence(self, db: AsyncSession, **values) -> None:
        """Check ownership and lock the row through the caller's transaction."""
        changed = await db.execute(update(Job).where(
            Job.operation_id == self.operation_id, Job.status == "running",
            Job.lease_id == self.lease_id, Job.lease_until > _now(db),
            select(Reservation.operation_id).where(
                Reservation.project_id == self.project_id, Reservation.operation_id == self.operation_id,
            ).exists(),
        ).values(values or {"status": "running"}).execution_options(synchronize_session=False))
        if changed.rowcount != 1:
            raise LeaseLost(self.operation_id)

    async def renew(self, seconds: float) -> None:
        async with get_db_session() as db:
            await self.fence(db, lease_until=_now(db) + seconds)


# LangGraph propagates context to async nodes and checkpoint tasks. Never attach a
# lease to the process-wide graph or progress service shared by concurrent runs.
current_lease: ContextVar[Lease | None] = ContextVar("generation_lease", default=None)


def media_prefix(project_id: str) -> str:
    """Preserve first-build keys. Edits and takeovers never overwrite earlier uploads."""
    lease = current_lease.get()
    if lease and (lease.attempts > 1 or lease.token_type == "edit"):
        return f"{project_id}/{lease.lease_id}"
    return project_id


async def claim(seconds: float, operation_id: str | None = None) -> Lease | None:
    async with get_db_session() as db:
        now = _now(db)
        available = or_(Job.status == "queued", (Job.status == "running") & (Job.lease_until <= now))
        candidate = select(Job.operation_id).where(
            available, select(Reservation.operation_id).where(Reservation.operation_id == Job.operation_id).exists(),
        )
        if operation_id is not None:
            candidate = candidate.where(Job.operation_id == operation_id)
        candidate = candidate.order_by(Job.created_at, Job.operation_id).limit(1).with_for_update(skip_locked=True)
        # One conditional write also serializes SQLite, which ignores FOR UPDATE.
        lease_id = str(uuid4())
        statement = (
            update(Job).where(Job.operation_id == candidate.scalar_subquery(), available)
            .values(status="running", lease_id=lease_id, lease_until=now + seconds, attempts=Job.attempts + 1)
            .returning(Job.operation_id, Job.project_id, Job.wizard, Job.attempts, Job.checkpoint)
            .execution_options(synchronize_session=False)
        )
        row = (await db.execute(statement)).one_or_none()
        if row is None:
            return None
        reservation = await db.get(Reservation, row.project_id)
        if not reservation or reservation.operation_id != row.operation_id:
            raise RuntimeError("Generation job has no matching reservation")
        return Lease(row.operation_id, row.project_id, reservation.user_id, reservation.token_type,
                     row.wizard, lease_id, row.attempts, row.checkpoint)
