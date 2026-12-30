"""Private operator tool. No web route, publication, billing, provider calls or save writes."""

import argparse
import asyncio
import fcntl
from pathlib import Path
from typing import Any, cast
from uuid import UUID

from backend.core import paths
from backend.db.session import get_db_session
from backend.models.schemas import GenerationJob, ModuleRollback, Project, ProjectWebBuild
from backend.schemas.agent_schemas import ArchitecturePlan, GameIR, GameIRV3, GamePlan3D, parse_game_ir
from backend.schemas.api_schemas import PlannedGame3D
from backend.services import delivery, generated_policy, release_policy
from backend.services.generated_policy import ContentHoldError
from backend.services.godot_v3.model_cache import read_file
from backend.services.godot_v3.module_edit import FloorEdit
from backend.services.ir_validator import validate_game_ir
from backend.services.web_build import source_root


async def recheck(project_id: str, run: str | None = None, *, ir_file: Path | None = None,
                  plan_file: Path | None = None) -> None:
    """Revalidate only a stored project or its current/pinned run. Never sign historical binaries."""
    if str(UUID(project_id)) != project_id or (run and str(UUID(run)) != run):
        raise ContentHoldError()
    root = release_policy.delivery_root()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (root / ("lock-" + delivery._key(project_id, run))).open("a") as lock:
        # Process exit releases the lock. Cancellation during capture leaves a durable hold.
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        async with get_db_session() as db:
            project = await db.get(Project, project_id)
            build = await db.get(ProjectWebBuild, project_id)
            if project is None or not project.user_id or (build is None) != (run is None):
                raise ContentHoldError()
            owner = cast(int, project.user_id)
            stored = cast(dict[str, Any], project.game_ir_data)
            source = paths.godot_project_path(project_id)
            wizard: dict[str, Any] = {}
            if build is not None and run is not None:
                job = await db.get(GenerationJob, run)
                pin = await db.get(ModuleRollback, project_id)
                if (not job or job.project_id != project_id or job.status != "completed"
                        or (run != build.run_id and (not pin or run != pin.run_id))):
                    raise ContentHoldError()
                wizard = cast(dict[str, Any], job.wizard)
                source = source_root(project_id) / run
                if run == build.run_id and not build.job_id and not source.exists():
                    source = paths.godot_project_path(project_id)
        delivery.quarantine(project_id, run)
        try:
            digest = await asyncio.to_thread(release_policy.snapshot, source)
            release_policy.check_revocation(digest)
            ir: GameIR | GameIRV3
            plan: ArchitecturePlan | GamePlan3D | None
            edit = None
            if wizard.get("status") == "planned":
                if "extension" in wizard:
                    edit = FloorEdit.model_validate(wizard)
                planned = edit or PlannedGame3D.model_validate(wizard)
                ir, plan = planned.game_ir, planned.plan
            else:
                ir = parse_game_ir(read_file(ir_file, 16 * 1024 * 1024) if ir_file else stored)
                plan = (ArchitecturePlan.model_validate_json(read_file(plan_file, 1024 * 1024))
                        if plan_file else None)
            if not validate_game_ir(ir, check_files=False).ok:
                raise ContentHoldError()
            generated_policy.check(wizard, ir, plan, final=True, plan=plan)
            await release_policy.review(source, ir, plan=plan, edit=edit, expected=digest)
            async with get_db_session() as db:
                current = await db.get(Project, project_id)
                if not current or current.user_id != owner:
                    raise ContentHoldError()
                delivery.admit(project_id, owner, run, source, digest)
        except Exception:
            raise ContentHoldError() from None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    review = actions.add_parser("recheck")
    review.add_argument("project", type=UUID)
    review.add_argument("--run", type=UUID)
    review.add_argument("--ir", type=Path, help="Trusted local archived IR for a legacy project")
    review.add_argument("--plan", type=Path, help="Archived 2D architecture plan if available")
    actions.add_parser("revoke").add_argument("snapshot", help="Reviewed source SHA-256")
    args = parser.parse_args()
    try:
        if args.action == "revoke":
            delivery.revoke(args.snapshot)
        else:
            asyncio.run(recheck(str(args.project), str(args.run) if args.run else None,
                                ir_file=args.ir, plan_file=args.plan))
    except Exception:
        parser.exit(1, "Operation incomplete. Keep delivery closed and request review.\n")
    print("Revoked." if args.action == "revoke" else "Source reviewed. Unproven exports still require a fresh build.")


if __name__ == "__main__":
    main()
