"""Generation progress. Each admission freezes the previous SQL snapshot.
Only the current claim can update the latest run. Redis and process caches
remain available to standalone graphs and older projects.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable
from uuid import uuid4

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.generation import LeaseLost, current_lease
from backend.models.schemas import ArchivedGenerationRun, GenerationProgressRecord
from backend.schemas.agent_schemas import WizardInput
from backend.schemas.api_schemas import PlannedGame3D
from backend.services.stage_eta import GRAPH_NODES, IR3_NODES, RunTiming, profile_key, recent_medians

logger = logging.getLogger("kotodama.services.progress")

#: Redis key prefix for the per-project progress blob.
REDIS_KEY_PREFIX = "generation:progress:"

#: Status values surfaced through ProjectStatusResponse.status.
STATUS_PENDING = "pending"
STATUS_RUNNING = "running"
STATUS_COMPLETED = "completed"
STATUS_FAILED = "failed"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def utcnow_iso() -> str:
    return utcnow().isoformat()


class ProgressEvent(BaseModel):
    """One structured progress event emitted during a generation run."""

    run_id: str | None = None
    stage: str  # pipeline node name: designer, architect, coder, ...
    progress_pct: int = Field(ge=0, le=100)
    message: str = ""
    status: str | None = None  # pending | running | completed | failed
    timestamp: str | None = None  # Only new events receive a clock reading.
    attempt_number: int | None = None
    error_message: str | None = None


class GenerationProgress(BaseModel):
    """Aggregated progress state for a single generation or edit."""

    project_id: str
    run_id: str | None = None
    operation: str | None = None
    user_id: str | None = None
    status: str = STATUS_PENDING
    progress_pct: int = Field(default=0, ge=0, le=100)
    current_stage: str | None = None
    attempt_number: int = 1
    started_at: str | None = None
    updated_at: str | None = None
    finished_at: str | None = None
    error_message: str | None = None
    timing: RunTiming | None = None  # absent in pre-36b snapshots
    durable_job: bool = False
    events: list[ProgressEvent] = Field(default_factory=list)
    #: Compact terminal outcome snapshot (success, attempt_number, scores...),
    #: filled by the orchestrator when the run finishes; surfaced as
    #: ProjectStatusResponse.result.
    result_snapshot: dict[str, Any] | None = None

    @classmethod
    def from_record(cls, record: GenerationProgressRecord) -> GenerationProgress:
        """Read pre-run snapshots without inferring an operation from an old job."""
        data = {
            "status": record.status, "progress_pct": record.progress_pct,
            "current_stage": record.current_stage, "attempt_number": record.attempt_number,
            "updated_at": record.updated_at.isoformat() if record.updated_at else None,
            "project_id": record.project_id, "error_message": record.error_message, **(record.progress_json or {}),
        }
        progress = cls.model_validate(data)
        if not progress.run_id and progress.timing:
            progress.run_id = progress.timing.run_id
        if progress.run_id:
            for event in progress.events:
                if event.run_id is None:
                    event.run_id = progress.run_id
        return progress

    @property
    def history_id(self) -> str:
        # A project can have at most one snapshot predating run identifiers.
        return self.run_id or "legacy"


class ProgressService:
    """Write/read progress events to Redis with an in-memory DB-style fallback.

    All public methods are safe to call without a running Redis server (or even
    without the ``redis`` package installed): every backend failure degrades to
    the local store, so API callers never crash when infra is offline.
    """

    def __init__(
        self,
        *,
        redis_client: Any | None = None,
        redis_url: str | None = None,
        ttl_seconds: int = 24 * 3600,
        db_persist_hook: Callable[[GenerationProgress], Awaitable[None]] | None = None,
        db_load_hook: Callable[[str], Awaitable[dict[str, Any] | None]] | None = None,
        clock: Callable[[], datetime] = utcnow,
    ):
        self._redis = redis_client
        self._redis_url = redis_url
        self._ttl = max(int(ttl_seconds), 60)
        self._db_persist_hook = db_persist_hook
        self._db_load_hook = db_load_hook
        # In-memory fallback ("DB fallback"): survives Redis outages and keeps
        # offline tests hermetic.  Bounded to avoid unbounded growth.
        self._store: dict[str, GenerationProgress] = {}
        self._max_projects = 512
        self.clock = clock

    # ------------------------------------------------------------------
    # Backend plumbing
    # ------------------------------------------------------------------
    def _get_redis(self) -> Any | None:
        """Return a connected sync redis client, or None when unavailable."""
        if self._redis is not None:
            return self._redis
        if not self._redis_url:
            return None
        try:  # lazy import: redis may be absent in minimal/offline envs
            import redis

            client = redis.Redis.from_url(
                self._redis_url, socket_connect_timeout=1.0, socket_timeout=1.0
            )
            client.ping()
        except Exception as e:  # pragma: no cover - depends on infra state
            logger.warning("ProgressService: Redis unavailable (%s); using in-memory store", e)
            self._redis_url = None  # don't retry the connection storm per event
            return None
        self._redis = client
        return client

    @staticmethod
    def redis_key(project_id: str) -> str:
        return f"{REDIS_KEY_PREFIX}{project_id}"

    def current(self, project_id: str) -> GenerationProgress | None:
        lease = current_lease.get()
        if lease and lease.project_id == project_id:
            return lease.progress
        return self._store.get(project_id)

    async def cache(self, progress: GenerationProgress) -> None:
        payload = progress.model_dump_json()
        # A detached task may retain the expired lease and its private working copy.
        self._store[progress.project_id] = progress.model_copy(deep=True) if progress.durable_job else progress
        if len(self._store) > self._max_projects:  # prune oldest by update time
            oldest = sorted(self._store.values(), key=lambda p: p.updated_at or "")[: -self._max_projects // 2]
            for stale in oldest:
                self._store.pop(stale.project_id, None)

        client = self._get_redis()
        if client is not None:
            try:
                await asyncio.to_thread(
                    client.set, self.redis_key(progress.project_id), payload, ex=self._ttl
                )
            except Exception as e:
                logger.warning("ProgressService: Redis write failed for %s: %s", progress.project_id, e)

    async def _write_backend(self, progress: GenerationProgress) -> None:
        lease = current_lease.get()
        if lease:
            if (lease.project_id, lease.operation_id) != (progress.project_id, progress.run_id):
                raise LeaseLost(lease.operation_id)
            # Working copies are private to each claim. Only the settlement
            # transaction may publish a terminal snapshot.
            lease.progress = progress
            if progress.status == STATUS_FAILED:
                return
            from backend.db.session import get_db_session

            async with get_db_session() as db:
                await lease.fence(db)
                if progress.status == STATUS_COMPLETED:
                    # Expose prepare_export timing while finalization is pending.
                    progress = progress.model_copy(update={
                        "status": STATUS_RUNNING, "result_snapshot": None, "finished_at": None,
                        "events": [e for e in progress.events if e.status != STATUS_COMPLETED],
                        "progress_pct": min(99, progress.progress_pct),
                    })
                await self.persist(db, progress)
            return
        await self.cache(progress)

        # DB mirror: only terminal snapshots hit Postgres by default (one row
        # per run, not one write per node event).  An injected hook keeps the
        # legacy per-event behaviour available for callers that want it.
        if self._db_persist_hook is not None:
            try:
                await self._db_persist_hook(progress)
            except Exception as e:
                logger.warning("ProgressService: DB persist hook failed for %s: %s", progress.project_id, e)
        elif progress.status in (STATUS_COMPLETED, STATUS_FAILED):
            await self.save_to_db(progress)

    async def _read_backend(self, project_id: str) -> GenerationProgress | None:
        """Read one snapshot: Redis first, then the injected DB hook."""
        client = self._get_redis()
        if client is not None:
            try:
                raw = await asyncio.to_thread(client.get, self.redis_key(project_id))
                if raw is not None:
                    if isinstance(raw, bytes):
                        raw = raw.decode("utf-8")
                    return GenerationProgress.model_validate(json.loads(raw))
            except Exception as e:
                logger.warning("ProgressService: Redis read failed for %s: %s", project_id, e)

        if self._db_load_hook is not None:
            try:
                data = await self._db_load_hook(project_id)
                if data is not None:
                    return GenerationProgress.model_validate(data)
            except Exception as e:
                logger.warning("ProgressService: DB load hook failed for %s: %s", project_id, e)
        else:
            record = await self.load_from_db(project_id)
            if record is not None:
                return record
        return None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    async def get_progress(self, project_id: str) -> GenerationProgress | None:
        """The fenced database row wins over stale process and Redis caches."""
        local = self._store.get(project_id)
        durable = await self.load_from_db(project_id)
        if durable and durable.durable_job:
            if not local or local.durable_job or (local.updated_at or "") <= (durable.updated_at or ""):
                return durable
        remote = await self._read_backend(project_id)
        if remote is not None:
            # A record written by another worker/process wins over a stale
            # local stub as long as this process has no live run for it.
            if local is None or (
                local.status == STATUS_PENDING and remote.status != STATUS_PENDING
                and (local.timing is None or (remote.timing and remote.timing.run_id == local.timing.run_id))
            ):
                return remote
            return local
        return local

    async def record_event(
        self, project_id: str, event: ProgressEvent, *, user_id: str | None = None,
    ) -> GenerationProgress:
        """Reject late or unfenced job events before touching even the cached snapshot."""
        progress = self.current(project_id) or await self.get_progress(project_id)
        lease = current_lease.get()
        if lease and (lease.project_id != project_id or not progress or progress.run_id != lease.operation_id):
            raise LeaseLost(lease.operation_id)
        if progress is None:
            if event.run_id:
                raise LeaseLost(event.run_id)
            progress = GenerationProgress(project_id=project_id, user_id=user_id, run_id=str(uuid4()))
        if (event.run_id and event.run_id != progress.run_id) or (progress.durable_job and not lease):
            return progress
        event = event.model_copy(update={
            "run_id": progress.run_id, "timestamp": event.timestamp or self.clock().isoformat(),
            "status": event.status or STATUS_RUNNING, "attempt_number": event.attempt_number or progress.attempt_number,
        })
        if user_id and not progress.user_id:
            progress.user_id = user_id

        progress.events.append(event)
        progress.status = event.status
        progress.current_stage = event.stage
        progress.progress_pct = max(progress.progress_pct, event.progress_pct)
        progress.attempt_number = max(progress.attempt_number, event.attempt_number)
        progress.updated_at = event.timestamp
        if event.error_message:
            progress.error_message = event.error_message
        if event.status == STATUS_COMPLETED and progress.timing and progress.timing.stage == "commit":
            # The graph also emits a final summary. Close commit exactly once.
            progress.timing.advance("prepare_export", self.clock())
        if event.status in (STATUS_COMPLETED, STATUS_FAILED):
            progress.finished_at = event.timestamp

        await self._write_backend(progress)
        return progress

    async def queue_run(
        self, db: AsyncSession, *, project_id: str, user_id: str, run_id: str, operation: str, wizard: WizardInput | PlannedGame3D,
    ) -> GenerationProgress:
        profile = profile_key(wizard, operation)
        estimates = await recent_medians(db, profile)
        now = self.clock()
        timing = RunTiming(run_id=run_id, profile=profile, since=now, estimates=estimates)
        if isinstance(wizard, PlannedGame3D):
            timing.is_3d = True
            timing.skipped = set(GRAPH_NODES).difference(IR3_NODES)
        else:
            if wizard.quest_complexity == "none":
                timing.skipped.add("quest_designer")
            if wizard.dialogue_depth == "none":
                timing.skipped.add("dialogue_writer")
        progress = GenerationProgress(
            project_id=project_id, user_id=user_id, status=STATUS_PENDING, timing=timing, durable_job=True,
            run_id=run_id, operation=operation,
            started_at=now.isoformat(), updated_at=now.isoformat(), current_stage="queue",
        )
        await self.persist(db, progress, admission=True)
        return progress

    async def start_run(self, project_id: str, *, user_id: str | None = None) -> GenerationProgress:
        """Consume the HTTP admission once, or start a standalone graph run."""
        now = self.clock()
        progress = self.current(project_id)
        if progress and progress.status == STATUS_PENDING and progress.timing and progress.user_id == user_id:
            progress.timing.advance("setup", now)
            progress.current_stage = "setup"
            progress.status = STATUS_RUNNING
            progress.updated_at = now.isoformat()
        else:
            progress = GenerationProgress(
                project_id=project_id, user_id=user_id, run_id=str(uuid4()), status=STATUS_RUNNING,
                started_at=now.isoformat(), updated_at=now.isoformat(),
            )
        await self._write_backend(progress)
        return progress

    async def begin_node(self, project_id: str, node: str, attempt: int, skipped: set[str]) -> None:
        progress = self.current(project_id)
        if progress is None or progress.timing is None:
            return
        now = self.clock()
        progress.timing.advance(node, now)
        progress.timing.skipped = skipped
        progress.current_stage = node
        progress.attempt_number = max(progress.attempt_number, attempt)
        progress.updated_at = now.isoformat()
        await self._write_backend(progress)

    def export_timing(self, project_id: str, run_id: str, *, automatic: bool) -> RunTiming | None:
        """Bind to the same worker and run. Late jobs must never update a newer edit."""
        progress = self._store.get(project_id)
        timing = progress.timing if progress and progress.status == STATUS_COMPLETED else None
        if not timing or timing.run_id != run_id or timing.stage != "prepare_export":
            return None
        if automatic:
            snapshot = timing.model_copy(deep=True)
            snapshot.advance("export_queue", self.clock())
            return snapshot
        # Retrying the published source starts a new wait. Do not count user
        # think time or replay a generation's measurements.
        return RunTiming(run_id=run_id, profile=timing.profile, stage="export_queue",
                         since=self.clock(), estimates=timing.estimates)

    async def finalize(
        self,
        project_id: str,
        *,
        success: bool,
        error_message: str | None = None,
        stage: str = "commit",
        message: str | None = None,
    ) -> GenerationProgress:
        """Record the terminal event (completed at 100% or failed as-is)."""
        existing = self.current(project_id)
        event = ProgressEvent(
            run_id=existing.run_id if existing else None,
            stage=stage,
            timestamp=self.clock().isoformat(),
            progress_pct=100 if success else (existing.progress_pct if existing else 0),
            message=message
            or ("Generation completed successfully" if success else (error_message or "Generation failed")),
            status=STATUS_COMPLETED if success else STATUS_FAILED,
            attempt_number=max(1, existing.attempt_number if existing else 1),
            error_message=None if success else error_message,
        )
        return await self.record_event(project_id, event)

    async def clear(self, project_id: str) -> None:
        """Drop all stored progress for a project (used by tests/cleanup)."""
        self._store.pop(project_id, None)
        client = self._get_redis()
        if client is not None:
            try:
                await asyncio.to_thread(client.delete, self.redis_key(project_id))
            except Exception as e:  # pragma: no cover - infra-dependent
                logger.warning("ProgressService: Redis delete failed for %s: %s", project_id, e)

    # ------------------------------------------------------------------
    # DB-backed persistence (Phase 7: survives Redis loss / TTL expiry)
    # ------------------------------------------------------------------
    @staticmethod
    async def persist(db: AsyncSession, progress: GenerationProgress, *, admission: bool = False) -> None:
        """Rotate the current row only inside the admission transaction."""
        record = await db.get(GenerationProgressRecord, progress.project_id, with_for_update=True)
        if record:
            previous = GenerationProgress.from_record(record)
            if previous.run_id != progress.run_id:
                if admission:
                    db.add(ArchivedGenerationRun(
                        project_id=progress.project_id, run_id=previous.history_id,
                        progress_json=previous.model_dump(mode="json"),
                    ))
                elif previous.durable_job or progress.durable_job:
                    raise LeaseLost(progress.run_id)
        await db.merge(GenerationProgressRecord(
            project_id=progress.project_id, progress_json=progress.model_dump(mode="json"),
            status=progress.status, progress_pct=progress.progress_pct, current_stage=progress.current_stage,
            attempt_number=progress.attempt_number, error_message=progress.error_message,
        ))

    @staticmethod
    async def history(
        db: AsyncSession, project_id: str, *, run_id: str | None = None, limit: int = 50, offset: int = 0,
    ) -> list[GenerationProgress]:
        """Newest first. Never consult a project checkpoint or export for historical data."""
        record = await db.get(GenerationProgressRecord, project_id)
        if not record:
            return []
        latest = GenerationProgress.from_record(record)
        if run_id == latest.history_id:
            return [latest]
        archive = ArchivedGenerationRun
        query = select(archive.progress_json).where(
            archive.project_id == project_id, archive.run_id != latest.history_id,
        )
        if run_id is not None:
            query = query.where(archive.run_id == run_id)
        head = [latest] if not offset and run_id is None else []
        rows = await db.scalars(query.order_by(archive.id.desc()).offset(max(0, offset - 1)).limit(limit - len(head)))
        return head + [GenerationProgress.model_validate(row) for row in rows]

    async def save_to_db(self, progress: GenerationProgress) -> None:
        """Best-effort mirror for standalone runs."""
        try:
            from backend.db.session import get_db_session

            async with get_db_session() as db:
                await self.persist(db, progress)
        except Exception as e:  # noqa: BLE001 - persistence must never raise
            logger.warning("ProgressService: DB save failed for %s: %s", progress.project_id, e)

    async def load_from_db(self, project_id: str) -> GenerationProgress | None:
        """Load one snapshot from Postgres; None when absent or DB offline."""
        try:
            from backend.db.session import AsyncSessionLocal

            async with AsyncSessionLocal() as session:
                record = await session.get(GenerationProgressRecord, project_id)
            return GenerationProgress.from_record(record) if record else None
        except Exception as e:  # noqa: BLE001 - read fallback must never raise
            logger.warning("ProgressService: DB load failed for %s: %s", project_id, e)
            return None

    async def list_project_ids_from_db(self) -> list[str]:
        """All project ids that have persisted progress (empty when DB offline)."""
        try:
            from backend.db.session import AsyncSessionLocal

            async with AsyncSessionLocal() as session:
                result = await session.execute(select(GenerationProgressRecord.project_id))
            return [row[0] for row in result.all()]
        except Exception as e:  # noqa: BLE001
            logger.warning("ProgressService: DB id listing failed: %s", e)
            return []

    async def get_progress_with_fallback(self, project_id: str) -> GenerationProgress | None:
        """Full read chain: memory → Redis → Postgres. None when truly unknown."""
        found = await self.get_progress(project_id)
        if found is not None:
            return found
        return await self.load_from_db(project_id)


# ----------------------------------------------------------------------
# Factory / singleton
# ----------------------------------------------------------------------
_progress_service: ProgressService | None = None


def get_progress_service() -> ProgressService:
    """Get or create the process-wide ProgressService singleton."""
    global _progress_service
    if _progress_service is None:
        redis_url = ""
        try:  # settings import must never break offline environments
            from backend.core.config import get_settings

            redis_url = get_settings().redis_url
        except Exception as e:  # pragma: no cover - defensive
            logger.warning("ProgressService: settings unavailable (%s); in-memory only", e)
        _progress_service = ProgressService(redis_url=redis_url)
    return _progress_service


def set_progress_service(service: ProgressService | None) -> None:
    """Override the singleton (dependency injection for tests)."""
    global _progress_service
    _progress_service = service
