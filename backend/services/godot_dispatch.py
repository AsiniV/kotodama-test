"""The backend sends project snapshots only. No command, host path or environment crosses IPC."""
import asyncio
import shutil
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.core.config import get_settings
from backend.services import godot_protocol as wire
from backend.services import media_inventory


def copy_project(source: Path, destination: Path) -> None:
    if source.resolve() != source or not source.is_dir():
        raise ValueError("Invalid Godot project")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        private = Path(temp) / "checked"
        shutil.copytree(source, private, symlinks=True,
                        ignore=shutil.ignore_patterns(".git", ".godot", "__pycache__"))
        if any(path.is_symlink() for path in private.rglob("*")):
            raise ValueError("Symlink in Godot project")
        media_inventory.check(private)
        private.rename(destination)


async def dispatch(project: Path, output: Path, timeout: int, **job) -> dict:
    budget = min(timeout, wire.MAX_SECONDS)
    if budget <= 0:
        raise TimeoutError
    if (project / "data/world_3d.json").is_file() or (project / "data/modules").is_dir():
        from backend.services.godot_v3 import check_module_snapshot

        await asyncio.to_thread(check_module_snapshot, project)
    await asyncio.to_thread(media_inventory.check, project)
    deadline = time.time() + budget
    try:
        # The worker stops the process at the deadline. Allow its final diagnostics to arrive.
        async with asyncio.timeout(budget + 1):
            reader, writer = await asyncio.open_unix_connection(get_settings().godot_worker_socket)
            try:
                await wire.send(writer, dict(job, deadline=deadline))
                await wire.send_files(writer, project, (p for p in project.rglob("*") if not p.is_dir()))
                result = await wire.receive(reader)
                if (result.get("status") not in ("ok", "timeout", "failed", "error")
                        or not isinstance(result.get("version"), str) or not result["version"].startswith("4.")
                        or not isinstance(result.get("error", ""), str)):
                    raise ValueError("Invalid Godot worker response")
                await wire.receive_files(reader, output, artifacts=True)
                return result
            finally:
                writer.close()
    except TimeoutError:
        raise
    except (OSError, EOFError, ValueError, asyncio.LimitOverrunError) as exc:
        if time.time() >= deadline:  # Includes the supervisor's hard stop at 300 seconds.
            raise TimeoutError from exc
        raise ValueError(f"Godot worker unavailable: {exc}") from exc
