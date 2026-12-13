"""Reconcile stranded generation and edit holds without replaying the graph."""
import logging

from sqlalchemy import literal, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.session import get_db_session
from backend.models.schemas import GenerationJob as Job
from backend.models.schemas import GenerationProgressRecord, Project, ProjectWebBuild
from backend.models.schemas import ProjectTokenReservation as Reservation
from backend.services.billing_service import get_billing_service
from backend.services.progress_service import GenerationProgress, ProgressService, utcnow_iso

logger = logging.getLogger(__name__)
TERMINAL = ("completed", "failed")


async def _repair_status(db: AsyncSession, hold: Reservation, paid: bool, error: str | None) -> None:
    """Only repair the project's current run. An edit never invalidates its base project."""
    pid, op = hold.project_id, hold.operation_id
    web = await db.get(ProjectWebBuild, pid)
    record = await db.get(GenerationProgressRecord, pid)
    progress = GenerationProgress.from_record(record) if record else None
    if (web and web.run_id != op) or (
        progress and (progress.project_id != pid or (progress.run_id and progress.run_id != op)
                      or (progress.timing and progress.timing.run_id != op))
    ):
        logger.warning("Skipped unrelated project snapshot during reservation recovery operation_id=%s", op)
        return

    if hold.token_type == "generation":
        # Older PostgreSQL installations have a native project_status enum.
        status = literal("ready" if paid else "failed", literal_execute=True)
        await db.execute(update(Project).where(Project.id == pid).values(status=status))
    if web and (not paid or web.status == "waiting"):
        # No worker remains to publish a waiting build. Preserve published builds on success.
        web.status = "failed" if paid else "blocked"
        web.job_id = None

    if progress is None:
        progress = GenerationProgress(project_id=pid, user_id=str(hold.user_id), run_id=op, operation=hold.token_type)
    elif not progress.run_id and hold.token_type == "edit":
        return  # Pre-run-ID snapshot may belong to a different edit.
    progress.durable_job = True  # SQL wins over stale caches and unfenced checkpoints.
    outcome = "completed" if paid else "failed"
    if progress.status != outcome:
        progress.status = outcome
        progress.current_stage = "commit" if paid else "failed"
        progress.error_message = None if paid else (error or "Generation failed")
        progress.updated_at = progress.finished_at = utcnow_iso()
        if paid:
            progress.progress_pct = 100
    progress.result_snapshot = {
        **(progress.result_snapshot or {}), "success": paid, "error_message": progress.error_message,
    }
    await ProgressService.persist(db, progress)


async def _recover(user_id: int, operation_id: str) -> bool:
    billing = get_billing_service()
    async with billing.account_transaction(user_id) as db:
        # The scan is only a hint. Admission and settlement take this same
        # account lock. A concurrent pass may already have released this hold.
        hold = await db.scalar(select(Reservation).where(
            Reservation.user_id == user_id, Reservation.operation_id == operation_id,
        ).with_for_update())
        if hold is None:
            return False
        job = await db.scalar(select(Job).where(Job.operation_id == operation_id).with_for_update())
        if job and job.status not in TERMINAL:
            return False
        owner = await db.scalar(select(Project.user_id).where(Project.id == hold.project_id))
        if owner != user_id or (job and job.project_id != hold.project_id):
            raise ValueError("Reservation owner or project mismatch")

        paid = await billing.reconcile_token(db, hold, job.status if job else None)
        error = None
        if not job:
            logger.warning(
                "Legacy reservation without job operation_id=%s project_id=%s user_id=%s token=%s "
                "policy=release_without_posting paid=%s",
                operation_id, hold.project_id, user_id, hold.token_type, paid,
            )
            if not paid:
                error = "Interrupted legacy run without an outstanding debit"
        else:
            if job.status == "completed" and not paid:
                error = "Reserved token was refunded or could not be settled"
                logger.warning("%s operation_id=%s", error, operation_id)
                job.status = "failed"
            job.lease_id = job.lease_until = job.checkpoint = None
        await _repair_status(db, hold, paid, error)
        await db.delete(hold)
    return True


async def reconcile_reservations() -> int:
    """Leave queued and running jobs to claim(), including expired leases."""
    async with get_db_session() as db:
        candidates = (await db.execute(
            select(Reservation.user_id, Reservation.operation_id)
            .outerjoin(Job, Job.operation_id == Reservation.operation_id)
            .where(Job.operation_id.is_(None) | Job.status.in_(TERMINAL))
        )).all()
    released = 0
    for user_id, operation_id in candidates:
        try:
            released += await _recover(user_id, operation_id)
        except Exception:
            # One inconsistent ledger must not prevent unrelated accounts from recovering.
            logger.exception("Reservation retained for review operation_id=%s user_id=%s", operation_id, user_id)
    return released
