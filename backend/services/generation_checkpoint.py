"""Protect LangGraph checkpoints and their workspace files with the same lease."""
import asyncio
import shutil
from pathlib import Path
from uuid import UUID, uuid4

from langgraph.checkpoint.base import BaseCheckpointSaver

from backend.core import paths
from backend.db.generation import Lease
from backend.db.session import get_db_session


def run_root(lease: Lease) -> Path:
    return paths.workspace_root() / ".generation" / lease.operation_id


def workspace(lease: Lease) -> Path:
    return run_root(lease) / lease.lease_id / lease.project_id


def prepare(lease: Lease, snapshot: str | None = None) -> Path:
    """Never let an expired node (including to_thread work) write into its successor."""
    target = workspace(lease)
    source = run_root(lease) / snapshot if snapshot else paths.project_workspace(lease.project_id)
    if source.resolve() != source or target.resolve() != target:
        raise ValueError("Invalid generation workspace")
    if snapshot or source.exists():
        shutil.copytree(source, target, symlinks=True)
    return target


def freeze(lease: Lease) -> str:
    # LangGraph writes checkpoints asynchronously. Freeze the files *before*
    # returning the node update, while the next node cannot mutate them.
    name = uuid4().hex
    shutil.copytree(workspace(lease), run_root(lease) / name, symlinks=True)
    return name


def publish(staged: Path, target: Path) -> None:
    """Called under the settlement row lock. Rename on the shared filesystem."""
    if not staged.exists():
        return
    if target.resolve() != target or staged.resolve() != staged:
        raise ValueError("Invalid generation workspace")
    target.parent.mkdir(parents=True, exist_ok=True)
    backup = staged.with_name(f"previous-{staged.name}")
    if target.exists():
        target.rename(backup)
    try:
        staged.rename(target)
    except OSError:
        if backup.exists():
            backup.rename(target)
        raise


def restore_module_workspace(lease: Lease) -> None:
    """A reclaimed, uncommitted edit may have died between workspace rename and SQL commit.

    Only the locked, nonterminal lease can reach this point. The previous Web job
    and its frozen source stay readable throughout, even before a reclaim.
    """
    for backup in run_root(lease).glob(f"*/previous-{lease.project_id}"):
        # Only lease directories (not checkpoint snapshots) contain publish backups.
        if str(UUID(backup.parent.name)) == backup.parent.name:
            publish(backup, paths.project_workspace(lease.project_id))


class GenerationSaver(BaseCheckpointSaver):
    """Fence the configured saver and keep one portable resume point in the job.

    A new process can rehydrate even a fresh MemorySaver. The graph is serial,
    so a completed superstep is also a consistent filesystem boundary.
    """

    def __init__(self, saver: BaseCheckpointSaver, lease: Lease | None = None):
        super().__init__(serde=saver.serde)
        self.lease = lease
        self.saver = saver
        self.get_next_version = saver.get_next_version
        self.snapshot = None

    async def restore(self, config: dict) -> None:
        if not self.lease or not self.lease.checkpoint:
            return
        kind, data = self.lease.checkpoint.split(b"\0", 1)
        checkpoint, metadata = self.serde.loads_typed((kind.decode(), data))
        self.snapshot = checkpoint["channel_values"].get("workspace_snapshot")
        if self.snapshot:
            self.snapshot = UUID(self.snapshot).hex
        # The external saver may have written a later step just before a
        # process died, without committing the corresponding job update.
        pinned = {**config["configurable"], "checkpoint_id": checkpoint["id"]}
        if not await self.saver.aget_tuple({"configurable": pinned}):
            async with get_db_session() as db:
                await self.lease.fence(db)
                await self.saver.aput(config, checkpoint, metadata, checkpoint["channel_versions"])
        config["configurable"] = pinned

    async def aget_tuple(self, config):
        return await self.saver.aget_tuple(config)

    async def aput(self, config, checkpoint, metadata, new_versions):
        # The older graph also puts Pydantic node outputs in "writes".
        # Postgres stores metadata as JSONB. Typed values live in the channels.
        metadata = {k: v for k, v in metadata.items() if k != "writes"}
        if not self.lease:
            return await self.saver.aput(config, checkpoint, metadata, new_versions)
        kind, data = self.serde.dumps_typed([checkpoint, metadata])
        async with get_db_session() as db:
            await self.lease.fence(db, checkpoint=kind.encode() + b"\0" + data)
            result = await self.saver.aput(config, checkpoint, metadata, new_versions)
        previous = self.snapshot
        self.snapshot = checkpoint["channel_values"].get("workspace_snapshot")
        if previous and self.snapshot != previous:
            await asyncio.to_thread(shutil.rmtree, run_root(self.lease) / previous, ignore_errors=True)
        return result

    async def aput_writes(self, config, writes, task_id, task_path=""):
        if not self.lease:
            return await self.saver.aput_writes(config, writes, task_id, task_path)
        async with get_db_session() as db:
            await self.lease.fence(db)
            await self.saver.aput_writes(config, writes, task_id, task_path)
