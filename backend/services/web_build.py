"""Run-scoped Godot inputs and the publication gate shared by preview and download."""
import asyncio
import hashlib
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import update

from backend.core import paths
from backend.db.session import get_db_session
from backend.models.schemas import ModuleRollback, ProjectWebBuild
from backend.services.godot_dispatch import copy_project


def save_key(project_id: str) -> str:
    """H19 base slot. The edited game writes to <base>.<edit run ID>."""
    return "kotodama.ir3." + hashlib.sha256(project_id.encode()).hexdigest()


def source_root(project_id: str) -> Path:
    # Private, outside the mutable workspace Git tree and the nginx exports mount.
    return paths.workspace_root() / ".web-sources" / project_id


def snapshot_source(project_id: str, run_id: str, *, staging: Path | None = None) -> None:
    """Stage generation privately. A manual retry already holds the Web row lock."""
    source = paths.godot_project_path(project_id)
    if staging is not None:
        work = staging.parent / project_id
        if work.is_dir():
            source = work / paths.GODOT_PROJECT_DIR_NAME
        copy_project(source, staging / run_id)
        return
    root = source_root(project_id)
    if root.resolve() != root or not source.is_dir():
        raise ValueError("Invalid Web export source")
    # Earlier jobs have their own run paths. Never publish a partial snapshot for retry.
    root.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root.parent) as temp:
        staged = Path(temp) / run_id
        copy_project(source, staged)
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


def complete_module_bundle(html: Path) -> bool:
    """Check the fixed Godot Web template as data, including truncated files with valid magic."""
    if not complete_bundle(html, check_magic=True):
        return False
    try:
        page = html.read_text(encoding="utf-8")
        config, _ = json.JSONDecoder().raw_decode(page.split("const GODOT_CONFIG = ", 1)[1])
        # Godot 4.3 omits the loader from fileSizes. Both Web templates end
        # with this global export. Check the tail without executing the JS.
        footer = b"window['Engine'] = Engine;\n}\n"
        with html.with_suffix(".js").open("rb") as loader:
            loader.seek(-len(footer), 2)
            if loader.read() != footer:
                return False
        return (
            config["executable"] == html.stem
            and f'src="{html.stem}.js"' in page
            and "window.KotodamaSave" in page and "</html>" in page
            and all(config["fileSizes"][path.name] == path.stat().st_size
                    for path in (html.with_suffix(".pck"), html.with_suffix(".wasm")))
        )
    except (OSError, ValueError, IndexError, KeyError, TypeError, RecursionError):
        return False


async def finish_web_build(
    project_id: str, run_id: str, job_id: str, success: bool, *, entry: Path | None = None,
) -> bool:
    from backend.services import release_policy

    if success:
        success = (entry is not None and entry.parent.name == job_id and entry.name == f"{project_id}_web.html"
                   and await asyncio.to_thread(release_policy.approved, entry))
    # A worker may finish after a retry, an edit or deletion, even on another API process.
    async with get_db_session() as db:
        changed = await db.execute(update(ProjectWebBuild).where(
            ProjectWebBuild.project_id == project_id,
            ProjectWebBuild.run_id == run_id,
            ProjectWebBuild.job_id == job_id,
            ProjectWebBuild.status == "exporting",
        ).values(status="ready" if success else "failed"))
        if changed.rowcount == 1 and success:
            await db.execute(update(ModuleRollback).where(
                ModuleRollback.project_id == project_id, ModuleRollback.edit_id == run_id,
            ).values(active_job_id=job_id))
    return changed.rowcount == 1
