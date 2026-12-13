"""Run-scoped Godot inputs and the publication gate shared by preview and download."""
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import update

from backend.core import paths
from backend.db.session import get_db_session
from backend.models.schemas import ProjectWebBuild


def source_root(project_id: str) -> Path:
    # Private, outside the mutable workspace Git tree and the nginx exports mount.
    return paths.workspace_root() / ".web-sources" / project_id


def copy_web_source(source: Path, destination: Path) -> None:
    if source.resolve() != source or not source.is_dir():
        raise ValueError("Invalid Web export source")
    shutil.copytree(source, destination, symlinks=True,
                    ignore=shutil.ignore_patterns(".git", ".godot", "__pycache__"))
    if any(path.is_symlink() for path in destination.rglob("*")):
        raise ValueError("Symlink in Web export source")


def snapshot_source(project_id: str, run_id: str, *, staging: Path | None = None) -> None:
    """Stage generation privately. A manual retry already holds the Web row lock."""
    source = paths.godot_project_path(project_id)
    if staging is not None:
        work = staging.parent / project_id
        if work.is_dir():
            source = work / paths.GODOT_PROJECT_DIR_NAME
        copy_web_source(source, staging / run_id)
        return
    root = source_root(project_id)
    if root.resolve() != root or not source.is_dir():
        raise ValueError("Invalid Web export source")
    # Earlier jobs have their own run paths. Never publish a partial snapshot for retry.
    root.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root.parent) as temp:
        staged = Path(temp) / run_id
        copy_web_source(source, staged)
        if root.exists():
            shutil.rmtree(root)
        root.mkdir()
        staged.rename(root / run_id)


def web_entry(project_id: str, owner: int | None, job_id: str) -> Path:
    return paths.project_exports(project_id, owner) / job_id / f"{project_id}_web.html"


def complete_bundle(html: Path, *, check_magic: bool = False) -> bool:
    try:
        if html.parent.resolve() != html.parent:
            return False
        for suffix in (".html", ".js", ".wasm", ".pck"):
            path = html.with_suffix(suffix)
            if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
                return False
        if check_magic:
            for suffix, magic in ((".wasm", b"\x00asm"), (".pck", b"GDPC")):
                with html.with_suffix(suffix).open("rb") as artifact:
                    if artifact.read(4) != magic:
                        return False
        return True
    except OSError:
        return False


async def finish_web_build(project_id: str, run_id: str, job_id: str, success: bool) -> bool:
    # A worker may finish after a retry, an edit or deletion, even on another API process.
    async with get_db_session() as db:
        changed = await db.execute(update(ProjectWebBuild).where(
            ProjectWebBuild.project_id == project_id,
            ProjectWebBuild.run_id == run_id,
            ProjectWebBuild.job_id == job_id,
            ProjectWebBuild.status == "exporting",
        ).values(status="ready" if success else "failed"))
    return changed.rowcount == 1
