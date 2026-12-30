"""
API routes for game generation endpoints.

Phase 7: ``/status/{id}`` reports *real* agent progress (Redis event stream +
Postgres fallback via :mod:`backend.services.progress_service`). The old mock
payloads are gone; every endpoint either does real workspace work or fails
honestly (404 / 501) instead of pretending.
"""
import asyncio
import base64
import io
import json
import logging
import os
import re
import shutil
import uuid
from collections.abc import Iterable
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from PIL import Image
from pydantic import BaseModel, ValidationError
from sqlalchemy import delete, insert, literal, select, update
from typing import List
from urllib.parse import quote

from backend.api.content import check_lore, require_standard
from backend.api.billing import TokenType, require_available_token
from backend.api.preview import current_web_build, metadata as preview_routes, require_owner
from backend.api.auth import Database
from backend.api.ownership import CurrentUser, ProjectOwner, confirm_delivery, get_collection, project_owner_id, require_grant
from backend.models.schemas import (
    GenerationJob, GenerationProgressRecord, ModuleRollback, Project, ProjectTokenReservation, ProjectWebBuild,
)
from backend.services import content_policy, generated_policy, generation_checkpoint
from backend.services.generation_worker import GenerationWorker
from backend.services.export_service import get_export_service, web_job
from backend.services.web_build import complete_module_bundle, save_key, snapshot_source, source_root
from backend.services import delivery, godot_dispatch, media_inventory, release_policy
from backend.services.audio_generator import valid_audio_id
from backend.services.godot_v3.module_edit import (
    REGISTRY, Applied, EditInput, ExtensionConflictError, FloorEdit, FloorRequest, catalog, fingerprint, plan_edit,
)
from backend.services.godot_v3.targeted_repair import digest as candidate_digest
from backend.services.ir3_planner import UnsupportedMechanicError, is_web_plan, plan_from_prompt
from backend.services.llm_client import LLMError, LLMSchemaValidationError
from backend.services.orchestration import get_orchestrator, settle_run
from backend.services.prompt_start import requests_3d, wizard_from_prompt
from backend.services.workspace_manager import get_workspace_manager
from backend.services.billing_service import get_billing_service
from backend.services.progress_service import GenerationProgress, ProgressEvent, get_progress_service
from backend.core import paths
from backend.db.generation import Lease, LeaseLost, current_lease
from backend.db.session import get_db_session
from backend.schemas.api_schemas import (
    GenerationResponse, PlannedGame3D, ProjectStatusResponse, PromptStartRequest, WebExportStatus,
)
# Canonical WizardInput lives in backend.schemas.agent_schemas (single source).
from backend.schemas.agent_schemas import AudioRequest, WizardInput

router = APIRouter()
router.include_router(preview_routes)
logger = logging.getLogger("kotodama.api.generation")


class DownloadMeta(BaseModel):
    """Metadata returned by ``GET /{project_id}/download?...&meta=true``."""

    project_id: str
    filename: str
    format: str
    size_bytes: int


async def _check_options(http: Request, user: CurrentUser, db: Database) -> None:
    """Inspect overrides before Pydantic drops wizard extras or rejects prompt extras."""
    try:
        body = await http.json()
    except ValueError:
        return  # FastAPI handles missing or invalid JSON.
    if not isinstance(body, dict):
        return
    if not http.query_params and body.keys() <= WizardInput.model_fields.keys() | {"save_copy"}:
        return  # The typed admission below covers these fields, including direct Python calls.
    # Keep duplicate query options and resolve conflicting signals across the whole submission.
    fields = {k: v for k, v in body.items() if k != "save_copy"}
    if "project_id" in http.path_params:
        await require_owner(http.path_params["project_id"], user, db)
    await require_standard(fields, *({k: v} for k, v in http.query_params.multi_items()))


@router.post("/start", response_model=GenerationResponse, dependencies=[Depends(_check_options)])
async def start_generation(
    request: WizardInput,
    background_tasks: BackgroundTasks,
    user: CurrentUser,
    db: Database,
):
    return await _start_generation(request, background_tasks, user, db)


@router.post("/start-prompt", response_model=GenerationResponse | PlannedGame3D, dependencies=[Depends(_check_options)])
async def start_from_prompt(
    request: PromptStartRequest, background_tasks: BackgroundTasks, user: CurrentUser, db: Database,
    plan_only: bool = False,
):
    """Queue 2D games and supported 3D round trips. Other 3D plans remain unbilled previews.

    Defaults are adventure, top_down (side_scroller for platformer), pixel_art,
    fantasy and small. The first 80 characters of the first nonblank line supply
    the name. No bindings, saving, monetization, quests, dialogue or Lore by default.
    """
    await require_standard(request.model_dump())
    # Avoid inference for ineligible users. _queue_run checks again under the account lock.
    await require_available_token(get_billing_service(), db, user.id, "generation")
    is_3d = requests_3d(request.text_description)
    if plan_only and not is_3d:
        raise HTTPException(422, "Plan preview requires an explicit 3D request")
    try:
        payload = await plan_from_prompt(request) if is_3d else await wizard_from_prompt(request)
        if isinstance(payload, PlannedGame3D):
            generated_policy.check(payload.plan, payload.game_ir, final=True)
    except generated_policy.ContentHoldError:
        raise _held_plan() from None
    except UnsupportedMechanicError as exc:
        raise HTTPException(422, {"code": "UNSUPPORTED_3D_MECHANIC", "unsupported": exc.names}) from exc
    except (LLMSchemaValidationError, ValidationError, json.JSONDecodeError) as exc:
        detail = "Invalid 3D plan from the model" if is_3d else "Invalid game preferences from the model"
        raise HTTPException(502, detail) from exc
    except LLMError as exc:
        raise HTTPException(503, "Game description service unavailable") from exc
    if isinstance(payload, PlannedGame3D):
        if plan_only or not is_web_plan(payload.plan):
            return payload
        return await _queue_run(
            payload, background_tasks, user.id, str(uuid.uuid4()), "generation", description=request.text_description,
        )
    return await _start_generation(payload, background_tasks, user, db, request.text_description)


def _held_plan() -> HTTPException:
    return HTTPException(403, {
        "policy": content_policy.STANDARD_ONLY, "policy_version": content_policy.POLICY_VERSION,
        "decision": "review", "reason_code": "GENERATED_CONTENT", "message": str(generated_policy.ContentHoldError()),
    })


async def _start_generation(
    request: WizardInput, tasks: BackgroundTasks, user: CurrentUser, db: Database, description: str | None = None,
):
    # Includes the resolved wizard from prompt extraction, before any reservation.
    await require_standard(request.model_dump())
    if request.lore_collection_id is not None:
        await check_lore(await get_collection(request.lore_collection_id, user, db), db)
    return await _queue_run(request, tasks, user.id, str(uuid.uuid4()), "generation", description=description)


@router.post("/{project_id}/edit", response_model=GenerationResponse, dependencies=[Depends(_check_options)])
async def edit_project(
    project_id: str, request: WizardInput | FloorRequest, background_tasks: BackgroundTasks,
    user: CurrentUser, db: Database,
):
    await require_owner(project_id, user, db)
    await require_standard(request.model_dump(exclude={"save_copy"}))
    save_copy = None
    if isinstance(request, FloorRequest):
        await require_available_token(get_billing_service(), db, user.id, "edit")
        save_copy = request.save_copy
        if save_copy and len(save_copy.encode()) > 4 * 1024 * 1024:
            raise HTTPException(422, "Oversized 3D save")
        build, _ = await current_web_build(project_id, user.id, db)
        if build.status != "ready" or not build.run_id:
            raise HTTPException(409, "Wait for a published 3D game before editing")
        job = await db.get(GenerationJob, build.run_id)
        if (not job or job.project_id != project_id or job.status != "completed"
                or job.wizard.get("status") != "planned"):
            raise HTTPException(409, "This project has no available 3D attachment")
        history = []
        try:
            if "extension" in job.wizard:
                base = FloorEdit.model_validate(job.wizard)
                if base.text_description == request.text_description:
                    raise HTTPException(409, "This extension is already installed")
                prior = Applied(
                    run_id=build.run_id, extension=base.extension, legacy_slot="base_job_id" not in job.wizard,
                )
                history = [*base.history, prior]
                if len(history) >= len(catalog(base.game_ir)):
                    raise HTTPException(409, "No free extension attachment")
            else:
                base = PlannedGame3D.model_validate(job.wizard)
            digest = await asyncio.to_thread(
                fingerprint, paths.godot_project_path(project_id), project_id, base.game_ir, history,
            )
        except (OSError, KeyError, ValueError) as exc:
            raise HTTPException(409, "Invalid 3D project source") from exc
        try:
            generated_policy.check(base.plan, base.game_ir, history, final=True)
            addition = await plan_edit(EditInput(
                text_description=request.text_description, host=base.game_ir, history=history,
            ))
            generated_policy.check(addition, final=True)
        except generated_policy.ContentHoldError:
            raise _held_plan() from None
        except ExtensionConflictError as exc:
            raise HTTPException(409, str(exc)) from exc
        except (LLMSchemaValidationError, ValueError) as exc:
            raise HTTPException(502, "Invalid 3D extension from the model") from exc
        except LLMError as exc:
            raise HTTPException(503, "Game description service unavailable") from exc
        if not addition:
            raise HTTPException(422, "Unsupported 3D extension request")
        request = FloorEdit(
            text_description=request.text_description, plan=base.plan, game_ir=base.game_ir,
            progression_check=base.progression_check, base_run_id=build.run_id, base_job_id=build.job_id,
            base_sha256=digest, extension=addition, history=history,
        )
    elif request.lore_collection_id is not None:
        await check_lore(await get_collection(request.lore_collection_id, user, db), db)
    return await _queue_run(request, background_tasks, user.id, project_id, "edit", save_copy=save_copy)


async def _queue_run(
    request: WizardInput | PlannedGame3D, tasks: BackgroundTasks, user_id: int, project_id: str, token: TokenType,
    *, description: str | None = None, save_copy: str | None = None,
):
    billing = get_billing_service()
    operation_id = project_id if token == "generation" else str(uuid.uuid4())
    async with billing.account_transaction(user_id) as db:
        if token == "edit" and await db.get(ProjectTokenReservation, project_id):
            raise HTTPException(409, "A run is already in progress for this project")
        await require_available_token(billing, db, user_id, token)
        if isinstance(request, PlannedGame3D):
            name, genre, lore_id = request.text_description.strip().splitlines()[0][:80], "3D", None
            wizard = request
        else:
            name, genre, lore_id = request.project_name[:255], request.genre[:100], request.lore_collection_id
            wizard = request.model_copy(update={"project_name": project_id})
        if token == "generation":
            await db.execute(insert(Project).values(
                id=project_id, user_id=user_id, name=name, genre=genre, description=description,
                **({"lore_collection_id": lore_id} if lore_id is not None else {}),
            ))
        else:
            status = await db.scalar(select(Project.status).where(Project.id == project_id, Project.user_id == user_id))
            if status is None:
                raise HTTPException(404, "Project not found")
            if status in {"failed", "generating"}:
                raise HTTPException(409, "Generate the game successfully before editing it")
            original = await db.scalar(select(GenerationJob.wizard).where(
                GenerationJob.project_id == project_id,
            ).order_by(GenerationJob.created_at).limit(1))
            if isinstance(request, FloorEdit):
                # Planning runs outside the lock. A competing edit may already have won admission.
                current = await db.get(ProjectWebBuild, project_id, with_for_update=True)
                release, _ = await current_web_build(project_id, user_id, db)
                if (not current or current.status not in {"ready", "blocked"} or release.status != "ready"
                        or (release.run_id, release.job_id) != (request.base_run_id, request.base_job_id)):
                    raise HTTPException(409, "Project changed during planning")
                await db.merge(ModuleRollback(
                    project_id=project_id, run_id=release.run_id, job_id=release.job_id, edit_id=operation_id,
                    data_key=save_key(project_id), save_version=2, save_copy=save_copy, active_job_id=None,
                ))
            elif original and original.get("status") == "planned":
                raise HTTPException(409, "The 2D wizard cannot edit a 3D project")
        # Track the attempt independently of the pinned playable 3D release.
        await db.merge(ProjectWebBuild(project_id=project_id, run_id=operation_id, job_id=None, status="waiting"))
        db.add(GenerationJob(
            operation_id=operation_id, project_id=project_id, wizard=wizard.model_dump(mode="json"),
        ))
        db.add(ProjectTokenReservation(
            project_id=project_id, user_id=user_id, operation_id=operation_id, token_type=token,
        ))
        await db.flush()
        service = get_progress_service()
        progress = await service.queue_run(
            db, project_id=project_id, user_id=str(user_id), run_id=operation_id, operation=token, wizard=request,
        )

    timing = progress.timing
    # Low-latency hint only. The lifespan poller claims the same committed
    # row after a crash, lost response or expired lease.
    tasks.add_task(GenerationWorker(_run_and_settle).run_once, operation_id)
    return GenerationResponse(
        success=True, project_id=project_id, message="Generation started" if token == "generation" else "Edit started",
        estimated_time_seconds=timing.remaining(service.clock()) if timing else None,
        estimated_credits=1, run_id=operation_id,
    )


async def _run_and_settle(lease: Lease) -> None:
    project_id, user_id = lease.project_id, lease.user_id
    operation_id, token = lease.operation_id, lease.token_type
    progress = get_progress_service()
    lease.progress = await progress.load_from_db(project_id)
    if (not lease.progress or lease.progress.run_id != operation_id or not lease.progress.timing
            or lease.progress.timing.run_id != operation_id):
        raise LeaseLost(operation_id)
    lease.progress.operation = token  # A pre-upgrade queued job may only have timing.run_id.

    job = None
    module = token == "edit" and lease.wizard.get("status") == "planned"
    if module and lease.attempts > 1:
        async with get_db_session() as db:
            await lease.fence(db)
            generation_checkpoint.restore_module_workspace(lease)
    context = current_lease.set(lease)
    try:
        try:
            model = PlannedGame3D if lease.wizard.get("status") == "planned" else WizardInput
            if token == "edit" and model is PlannedGame3D:
                model = FloorEdit
            result = await get_orchestrator().run_generation(
                wizard_input=model.model_validate(lease.wizard), user_id=str(user_id), project_id=project_id,
            )
        except LeaseLost:
            raise
        except Exception as exc:
            logger.exception("Run failed for %s", project_id)
            await progress.finalize(project_id, success=False, error_message=str(exc))
            result = {"success": False}

        # A cancelled copy thread may outlive its lease. It can only write
        # inside this claim's directory, never to the shared retry source.
        work = generation_checkpoint.workspace(lease)
        staged_web = work.parent / "web"
        if result.get("success"):
            async with get_db_session() as db:
                await lease.fence(db)
            try:
                await asyncio.to_thread(snapshot_source, project_id, operation_id, staging=staged_web)
                await asyncio.to_thread(
                    release_policy.require_source, staged_web / operation_id, result.get("release_sha256_v1"),
                )
                if media := result.get("media_sha256"):
                    await asyncio.to_thread(media_inventory.check, staged_web / operation_id, expected=media)
                if signature := result.get("candidate_sha256"):
                    if signature != await asyncio.to_thread(candidate_digest, staged_web / operation_id):
                        raise ValueError("3D source changed after worker acceptance")
                job = web_job(project_id, user_id, user_id, operation_id)
                if module:
                    revision = json.loads((staged_web / operation_id / REGISTRY).read_bytes())["save_revision"]
                    if revision != operation_id:
                        raise ValueError("Wrong 3D data revision")
                    timing = lease.progress.timing
                    timing.advance("export_queue", progress.clock())
                    timing.advance("export", progress.clock())
                    entry = await get_export_service().prepare_module(job, staged_web)
            except generated_policy.ContentHoldError as exc:
                job = None
                await progress.finalize(project_id, success=False, stage="failed", error_message=str(exc))
                result = {"success": False}
                if lease.progress.result_snapshot:
                    lease.progress.result_snapshot.update(success=False, error_message=str(exc))
            except Exception:
                logger.exception("Could not stage Web export for %s", project_id)
                if module or result.get("candidate_sha256"):
                    job = None
                    message = "3D Web export failed."
                    if module:
                        message += " The previous release is still playable."
                    await progress.finalize(project_id, success=False, stage="failed", error_message=message)
                    result = {"success": False}
                    if lease.progress.result_snapshot:
                        lease.progress.result_snapshot.update(success=False, error_message=message)

        billing = get_billing_service()
        async with billing.account_transaction(user_id) as db:
            await lease.fence(db)
            if module:
                # A stale attempt must lose before any ledger or shared filesystem change.
                current = await db.get(ProjectWebBuild, project_id, with_for_update=True)
                pin = await db.get(ModuleRollback, project_id, with_for_update=True)
                if (not current or current.run_id != operation_id or current.status != "waiting"
                        or not pin or pin.edit_id != operation_id or pin.run_id != lease.wizard["base_run_id"]
                        or pin.job_id != lease.wizard["base_job_id"]):
                    raise LeaseLost(operation_id)
                pin.save_copy = None
            try:
                charged = await settle_run(
                    result, billing, user_id=user_id, project_id=project_id,
                    token=token, operation_id=operation_id, locked_db=db,
                )
            except RuntimeError as exc:
                charged = False
                await progress.finalize(project_id, success=False, error_message=str(exc))
                if lease.progress.result_snapshot:
                    lease.progress.result_snapshot.update(success=False, error_message=str(exc))
            # Validate the ledger write before publishing files. A crash here
            # rolls back the posting and leaves the original hold claimable.
            await db.flush()
            await lease.fence(db, status="completed" if charged else "failed",
                              lease_id=None, lease_until=None, checkpoint=None)
            if not module and (charged or token == "generation"):
                generation_checkpoint.publish(work, paths.project_workspace(project_id))
            if charged and (job or result.get("release_sha256_v1")):
                # The locked DB row selects the run only at commit. A crashed writer cannot
                # publish a candidate through a stale job, a legacy lookup or a failed run.
                approved = staged_web / operation_id
                if not approved.is_dir():
                    approved = paths.godot_project_path(project_id)
                await asyncio.to_thread(delivery.admit, project_id, user_id, operation_id, approved,
                                        result.get("release_sha256_v1"))
                if job:
                    job.config.grant = delivery.require(project_id, user_id, operation_id)
            else:
                job = None
            if job and not module:
                try:
                    generation_checkpoint.publish(staged_web, source_root(project_id))
                except (OSError, ValueError):
                    job = None
                    logger.exception("Could not publish Web source for %s", project_id)
            await db.execute(update(ProjectWebBuild).where(
                ProjectWebBuild.project_id == project_id, ProjectWebBuild.run_id == operation_id,
            ).values(status=("ready" if module else "exporting") if job else ("failed" if charged else "blocked"),
                     job_id=job.job_id if job else None))
            if token == "generation":
                # Older Postgres installations use a native project_status enum.
                status = literal("ready" if charged else "failed", literal_execute=True)
                await db.execute(update(Project).where(Project.id == project_id).values(status=status))
            await progress.persist(db, lease.progress)
            await db.execute(delete(ProjectTokenReservation).where(ProjectTokenReservation.operation_id == operation_id))
            if module and job:
                pin.active_job_id = job.job_id
                await db.flush()
                if not complete_module_bundle(entry):
                    raise ValueError("Module Web bundle changed before publication")
                # The DB commit is the publication point. Keep the old run source and Web job intact.
                release_policy.promote_module(entry, job.config.output_path, source_root(project_id) / operation_id)
                generation_checkpoint.publish(staged_web / operation_id, source_root(project_id) / operation_id)
                generation_checkpoint.publish(entry.parent, job.config.output_path.parent)
                generation_checkpoint.publish(work, paths.project_workspace(project_id))
    finally:
        current_lease.reset(context)

    await progress.cache(lease.progress)
    await asyncio.to_thread(shutil.rmtree, generation_checkpoint.run_root(lease), ignore_errors=True)
    if module and job:
        get_export_service().record_module(job)
        await lease.progress.timing.published(progress.clock())
    elif job:
        service = get_export_service()
        if await service.queue_web_job(job, automatic=True):
            await service.process_queue()


@router.post("/generate-audio")
async def trigger_audio_generation(
    game_id: str,
    audio_requests: List[AudioRequest],
    http: Request,
    background_tasks: BackgroundTasks,
    user: CurrentUser,
    db: Database,
):
    """Queue ACE-Step 1.5 music and Stable Audio 3 Small-SFX background tasks."""
    await project_owner_id(game_id, user, db)
    if any(not valid_audio_id(req.id) for req in audio_requests):
        raise HTTPException(422, "Audio IDs must be filenames")
    raw = await http.json()
    await require_standard(*raw)
    # The current API supports only instrumental music and effects. Pydantic's
    # ignored extras cannot turn speech or a reference into an approved SFX.
    if any(item.keys() - AudioRequest.model_fields.keys() for item in raw):
        raise _held_plan()
    # Canonical layout (backend/core/paths.py): staging dir
    # {workspace_root}/{game_id}/assets/audio — the same directory
    # GodotIntegrator copies from during integration.
    workspace_path = str(
        paths.staging_assets_path(game_id) / "audio"
    )
    os.makedirs(workspace_path, exist_ok=True)

    try:
        from backend.services.audio_generator import get_audio_engine

        engine = get_audio_engine()
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))

    for req in audio_requests:
        background_tasks.add_task(
            _process_audio_task,
            req=req,
            engine=engine,
            workspace_path=workspace_path,
            game_id=game_id,
        )

    return {
        "status": "queued",
        "message": "Audio generation started",
        "queued": len(audio_requests),
        "workspace_path": workspace_path,
    }


async def _process_audio_task(req: AudioRequest, engine, workspace_path: str, game_id: str):
    """Обёртка над backend.services.audio_generator.process_audio_task."""
    from backend.services.audio_generator import process_audio_task

    try:
        return await process_audio_task(req, engine, workspace_path, game_id)
    except generated_policy.ContentHoldError as exc:
        # The queue response has already been sent. Never upload or emit provider data.
        logger.warning("%s", exc)
        return None


def _playtest_thumbnail(project_id: str, grant: delivery.Grant) -> str | None:
    """Return a bounded thumbnail from the latest captured playtest inside this workspace."""
    if not grant.thumbnail:
        return None
    grant.source(paths.godot_project_path(project_id))
    evidence = paths.project_workspace(project_id) / "playtests"
    if evidence.resolve() != evidence:
        return None
    frames = []
    for frame in evidence.glob("run-*/frame-*.png"):
        number = frame.stem.removeprefix("frame-")
        if number.isdecimal() and frame.resolve() == frame and frame.is_file():
            frames.append((frame.parent.stat().st_mtime_ns, int(number), frame))
    if not frames:
        return None
    data = release_policy.read_file(max(frames)[2], 4 * 1024 * 1024)
    if release_policy.sha(data) != grant.thumbnail:
        return None
    with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
        if image.width * image.height > 16_777_216:
            return None
        image.thumbnail((560, 315))
        output = io.BytesIO()
        image.convert("RGB").save(output, "JPEG", quality=78)
    return "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode("ascii")


def _remaining_seconds(web: WebExportStatus, view: dict | None) -> int | None:
    if web.status == "ready":
        return 0
    if web.status == "exporting" and web.job_id:
        job = get_export_service().get_job_status(web.job_id)
        timing = job.timing if job else None
    elif web.status == "waiting" and view and view["status"] != "failed":
        timing = view.get("timing")
    else:
        return None
    if not timing or timing.run_id != web.run_id:
        return None
    return timing.remaining(get_progress_service().clock())


def _diagnostic(value: str | None) -> str | None:
    # Old Redis/SQL snapshots may contain signed paths or inline previews in messages.
    if value and "validation error" in value and "input_value=" in value:
        # Keep the failing field name without echoing Pydantic input or documentation URLs.
        value = value.split("\n  ", 1)[0]
    if value and (len(value) > 1024 or re.search(
            r"(?i)//|(?:data|blob):|[?&](?:token|signature|x-amz-)|/(?:api/|games/|exports/|workspace/)"
            r"|(?:^|\s)/|[\\<]|[a-z0-9+/]{96}", value)):
        return "Private diagnostic withheld"
    return value


def _metrics(result: dict | None) -> dict | None:
    """Progress is not a delivery channel. Project only known metric shapes, even on cache hits."""
    if result is None:
        return None
    safe = {k: v for k, v in result.items() if k in {
        "success", "attempt_number", "stability_score", "playtest_timed_out", "level_seed",
        "qa_passed", "generated_files",
    } and (v is None or isinstance(v, (int, float)))}
    if "error_message" in result and isinstance(result["error_message"], (str, type(None))):
        safe["error_message"] = _diagnostic(result["error_message"])
    if isinstance(values := result.get("stage_seconds"), dict):
        safe["stage_seconds"] = {
            k: v for k, v in values.items() if re.fullmatch(r"[\w-]{1,64}", k)
            and isinstance(v, list) and all(isinstance(n, (int, float)) for n in v)
        }
    if isinstance(values := result.get("art_seeds"), dict):
        safe["art_seeds"] = {k: v for k, v in values.items() if re.fullmatch(r"[\w-]{1,64}", k)
                             and isinstance(v, str) and re.fullmatch(r"-?\d{1,24}", v)}
    for key in ("rooms_visited", "requested_slots", "repairs"):
        if isinstance(items := result.get(key), list):
            pattern = r"[\w.-]+ [\w.-]+ -> \w+ [a-f0-9]{64}" if key == "repairs" else r"[\w.-]{1,80}"
            safe[key] = [v for v in items if isinstance(v, str) and re.fullmatch(pattern, v)]
    return safe


class RunSummary(BaseModel):
    project_id: str
    run_id: str
    operation: TokenType | None
    legacy: bool
    status: str
    progress: int
    current_agent: str | None
    attempt_number: int
    started_at: str | None
    updated_at: str | None
    finished_at: str | None

    @classmethod
    def from_progress(cls, p: GenerationProgress):
        return cls(
            project_id=p.project_id, run_id=p.history_id, operation=p.operation, legacy=p.operation is None,
            status=p.status, progress=p.progress_pct, current_agent=_diagnostic(p.current_stage),
            attempt_number=p.attempt_number, started_at=p.started_at, updated_at=p.updated_at, finished_at=p.finished_at,
        )


class RunDetail(RunSummary):
    events: list[ProgressEvent]
    error_message: str | None
    result: dict | None


@router.get("/{project_id}/runs", response_model=list[RunSummary])
async def list_runs(
    project_id: str, owner_id: ProjectOwner, db: Database,
    limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
):
    """List saved snapshots in reverse admission order, including the latest."""
    runs = await get_progress_service().history(db, project_id, limit=limit, offset=offset)
    return [RunSummary.from_progress(run) for run in runs]


@router.get("/{project_id}/runs/{run_id}", response_model=RunDetail)
async def get_run(project_id: str, run_id: str, owner_id: ProjectOwner, db: Database):
    """A snapshot and its recorded events, without the current project's live Web state."""
    runs = await get_progress_service().history(db, project_id, run_id=run_id)
    if not runs:
        raise HTTPException(404, "Run not found")
    run = runs[0]
    return RunDetail(
        **RunSummary.from_progress(run).model_dump(),
        events=[event.model_copy(update={
            key: _diagnostic(getattr(event, key))
            for key in ("run_id", "stage", "message", "status", "timestamp", "error_message")
        }) for event in run.events],
        error_message=_diagnostic(run.error_message), result=_metrics(run.result_snapshot),
    )


@router.get("/status/{project_id}", response_model=ProjectStatusResponse, response_model_exclude_unset=True)
async def get_generation_status(
    project_id: str, owner_id: ProjectOwner, db: Database, user: CurrentUser, include_thumbnail: bool = False,
):
    """
    Real generation status for a project (Phase 7 — no mocks).

    Data sources, merged by the orchestrator:
    - Redis progress event stream written on every node transition
      (``generation:progress:{id}``, TTL'd), mirrored to Postgres at the end
      of each run — survives restarts and multi-worker deployments;
    - the live LangGraph checkpoint when reachable (freshest state + logs).

    Returns:
    - status: "pending" | "running" | "completed" | "failed"
    - progress: 0-100 percentage at the last completed graph boundary
    - estimated_time_seconds: measured time left through Web publication, or null
    - current_agent: which pipeline stage is currently running
    - logs: real messages produced by the agents so far
    - result: final outcome snapshot once the run finished
    - 404 when the project id is unknown to both stores
    """
    orchestrator = get_orchestrator()

    view = None
    try:
        view = await orchestrator.get_status(project_id)
    except Exception as e:
        logger.exception("get_status failed for %s: %s", project_id, e)
        # Fall back to the raw durable record if the merge layer breaks.
        progress = await get_progress_service().get_progress_with_fallback(project_id)
        if progress is not None:
            view = {
                "run_id": progress.history_id,
                "status": progress.status,
                "progress": progress.progress_pct,
                "current_stage": progress.current_stage,
                "attempt_number": progress.attempt_number,
                "logs": [ev.message for ev in progress.events[-50:] if ev.message],
                "error_message": progress.error_message,
                "result": progress.result_snapshot,
                "timing": progress.timing,
            }

    if user.id == owner_id:
        web_export, _ = await current_web_build(project_id, owner_id, db, fallback=False)
    else:
        # Administrators retain operational metadata without opening private files.
        build = await db.get(ProjectWebBuild, project_id)
        web_export = (WebExportStatus(status=build.status, run_id=build.run_id, job_id=build.job_id)
                      if build else WebExportStatus(status="missing"))
    eta = _remaining_seconds(web_export, view)
    if view is None:
        # A published bundle can outlive the progress store, including on legacy projects.
        if web_export.status in {"ready", "exporting", "failed"}:
            return ProjectStatusResponse(project_id=project_id, run_id=web_export.run_id, status="completed", progress=100,
                                         web_export=web_export, estimated_time_seconds=eta)
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")

    response = ProjectStatusResponse(
        project_id=project_id, web_export=web_export, estimated_time_seconds=eta,
        run_id=view.get("run_id"),
        status=view["status"],
        progress=int(view["progress"]),
        current_agent=_diagnostic(view["current_stage"]),
        logs=[_diagnostic(line) for line in view["logs"]],
        attempt_number=int(view["attempt_number"]),
        error_message=_diagnostic(view.get("error_message")),
        result=_metrics(view.get("result")),
    )
    if user.id == owner_id and view.get("timing") and view["timing"].is_3d:
        response.is_3d = True
        playable, html = await current_web_build(project_id, owner_id, db)
        if html:
            response.playable = playable
            if playable.run_id and playable.run_id != project_id:
                job = await db.get(GenerationJob, playable.run_id)
                if job and job.project_id == project_id and "extension" in job.wizard:
                    edit = FloorEdit.model_validate(job.wizard)
                    entries = catalog(edit.game_ir)
                    index = len(edit.history) + 1
                    if index < len(entries):
                        response.next_extension = entries[index].module_id
    if user.id == owner_id and include_thumbnail and response.status == "completed":
        try:
            if web_export.status in {"blocked", "waiting"} or view.get("run_id") not in {None, "legacy", web_export.run_id}:
                raise generated_policy.ContentHoldError()
            grant = delivery.require(project_id, owner_id, web_export.run_id)
            response.thumbnail = await asyncio.to_thread(_playtest_thumbnail, project_id, grant)
            await confirm_delivery(db, grant)
        except (OSError, ValueError, Image.DecompressionBombError, generated_policy.ContentHoldError):
            # A missing or unreadable optional capture must never hide generation status.
            response.thumbnail = None
    return response


@router.get("/{project_id}/download")
async def download_project(
    project_id: str,
    owner_id: ProjectOwner,
    user: CurrentUser,
    db: Database,
    tasks: BackgroundTasks,
    format: str = Query(default="web", pattern="^(web|apk|source)$"),
    meta: bool = Query(default=False),
) -> Response:
    """
    Download the generated project.

    Formats:
    - source: zipped Godot project (``godot_project/`` of the workspace)
    - web / apk: exported build from ``exports/{owner_id}/{project_id}/`` (produced by
      the export pipeline, Phase 9)

    With ``?meta=true`` the endpoint only reports whether the artifact exists
    and its size (used by the frontend before triggering a big download).
    Unknown project → 404; known project whose artifact was never built → 501.
    """
    if owner_id != user.id:
        raise HTTPException(404, "Project not found")
    if format == "source":
        features = await get_billing_service().get_user_features(user.id, db)
        if not features["source_code_export"]:
            raise HTTPException(403, "Source code export requires Diamond")
    ws_root = paths.workspace_root().resolve()
    safe_id = _validate_project_id(project_id, ws_root)
    workspace = ws_root / safe_id

    if format == "web":
        web, html = await current_web_build(safe_id, owner_id, db)
        if html is None:
            _raise_artifact_or_unknown(project_id, workspace, format)
        grant = require_grant(safe_id, owner_id, web.run_id)
        file_path = await _checked_download(tasks, grant, html, f"{safe_id}_web.zip")
    else:
        build = await db.get(ProjectWebBuild, safe_id)
        run = build.run_id if build else None
        source_dir = workspace / paths.GODOT_PROJECT_DIR_NAME
        if await db.get(ModuleRollback, safe_id):
            release, _ = await current_web_build(safe_id, owner_id, db)
            if release.status != "ready" or not release.run_id:
                raise HTTPException(403, str(generated_policy.ContentHoldError()))
            run = release.run_id
            source_dir = source_root(safe_id) / run
        elif build and build.status in {"waiting", "blocked"}:
            raise HTTPException(403, str(generated_policy.ContentHoldError()))
        grant = require_grant(safe_id, owner_id, run)
        if format == "source":
            with TemporaryDirectory() as temp:
                checked = Path(temp) / "source"
                try:
                    await asyncio.to_thread(godot_dispatch.copy_project, source_dir, checked)
                    await asyncio.to_thread(grant.source, checked)
                except (OSError, ValueError, generated_policy.ContentHoldError):
                    raise HTTPException(403, str(generated_policy.ContentHoldError())) from None
                files = (p for p in checked.rglob("*") if p.name != media_inventory.PIN)
                file_path = await _archive_download(tasks, f"{safe_id}_source.zip", checked, files)
        else:
            apk = _project_apk(safe_id, owner_id)
            if apk is None:
                _raise_artifact_or_unknown(project_id, workspace, format)
            file_path = await _checked_download(tasks, grant, apk)
    await confirm_delivery(db, grant, web.job_id if format == "web" else None)
    filename = file_path.name

    if meta:
        meta_model = DownloadMeta(
            project_id=project_id,
            filename=filename,
            format=format,
            size_bytes=file_path.stat().st_size,
        )
        return JSONResponse(content=meta_model.model_dump())

    return FileResponse(
        path=str(file_path),
        media_type="application/zip" if format in {"source", "web"} else "application/octet-stream",
        filename=filename,
        headers={"Content-Disposition": f'attachment; filename="{quote(filename)}"'},
    )


def _validate_project_id(project_id: str, ws_root: Path) -> str:
    """Reject traversal/absolute ids before touching the filesystem."""
    candidate = Path(project_id)
    if (
        not project_id
        or candidate.is_absolute()
        or ".." in candidate.parts
        or "/" in project_id
        or "\\" in project_id
    ):
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
    resolved = (ws_root / candidate).resolve()
    if resolved != ws_root / candidate or resolved == ws_root:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
    return project_id


def _raise_artifact_or_unknown(project_id: str, workspace: Path, format: str) -> None:
    """404 when the project never existed, 501 when the artifact isn't built."""
    if not workspace.is_dir():
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
    raise HTTPException(
        status_code=501,
        detail=(
            f"{format} artifact for {project_id} has not been generated yet; "
            "run generation (or the export pipeline) first"
        ),
    )


async def _checked_download(
    tasks: BackgroundTasks, grant: delivery.Grant, entry: Path, archive_name: str | None = None,
) -> Path:
    temporary = TemporaryDirectory()
    tasks.add_task(temporary.cleanup)
    destination = Path(temporary.name) / (archive_name or entry.name)

    def prepare():
        files = grant.files(entry, "web" if archive_name else "android", everything=True)
        if archive_name:
            with ZipFile(destination, "w", compression=ZIP_DEFLATED) as archive:
                for name, data in files.items():
                    archive.writestr(name, data)
        else:
            destination.write_bytes(files[entry.name])

    try:
        await asyncio.to_thread(prepare)
    except generated_policy.ContentHoldError as exc:
        temporary.cleanup()
        raise HTTPException(403, str(exc)) from None
    return destination


async def _archive_download(tasks: BackgroundTasks, filename: str, root: Path, files: Iterable[Path]) -> Path:
    temporary = TemporaryDirectory()
    tasks.add_task(temporary.cleanup)
    destination = Path(temporary.name) / filename
    try:
        await asyncio.to_thread(_zip_files, destination, root, files)
    except generated_policy.ContentHoldError as exc:
        temporary.cleanup()
        raise HTTPException(403, str(exc)) from None
    return destination


def _zip_files(destination: Path, root: Path, files: Iterable[Path]) -> None:
    with ZipFile(destination, "w", compression=ZIP_DEFLATED) as archive:
        for path in files:
            if path.resolve() == path and path.is_file():
                if destination.name.endswith("_web.zip") and path.suffix in {".png", ".ico", ".svg"}:
                    archive.writestr(path.relative_to(root).as_posix(), media_inventory.web_image(path))
                else:
                    archive.write(path, path.relative_to(root))


def _project_apk(project_id: str, owner_id: int) -> Path | None:
    # Earlier builds used a flat, project-specific directory.
    for directory in (paths.project_exports(project_id, owner_id), paths.exports_dir() / project_id):
        candidates = [p for p in directory.rglob("*.apk") if p.resolve() == p and p.is_file()]
        if candidates:
            return max(candidates, key=lambda p: p.stat().st_mtime)
    return None


@router.delete("/{project_id}")
async def delete_project(project_id: str, owner_id: ProjectOwner, db: Database):
    """Delete a project workspace and all its progress records."""
    ws_root = paths.workspace_root().resolve()
    safe_id = _validate_project_id(project_id, ws_root)
    workspace = ws_root / safe_id
    resolved = workspace.resolve()
    if resolved == ws_root or ws_root not in resolved.parents:
        raise HTTPException(status_code=400, detail="Refusing to delete protected path")
    if workspace.is_dir():
        await _remove_workspace(resolved, project_id)
    sources = source_root(safe_id)
    if sources.resolve() == sources and sources.is_dir():
        await asyncio.to_thread(shutil.rmtree, sources)
    await db.execute(delete(Project).where(Project.id == project_id, Project.user_id == owner_id))

    # Drop durable progress so /status/{id} returns 404 afterwards.
    await db.execute(delete(GenerationProgressRecord).where(GenerationProgressRecord.project_id == project_id))
    try:
        await get_progress_service().clear(project_id)
    except Exception as e:  # pragma: no cover - defensive cleanup
        logger.warning("Progress clear failed for %s: %s", project_id, e)

    return {"success": True, "message": f"Project {project_id} deleted"}


async def _remove_workspace(resolved: Path, project_id: str) -> None:
    # Real deletion through the workspace manager (git metadata included);
    # fall back to plain rmtree if the manager fails on a broken repo.
    removed = False
    try:
        workspace_manager = get_workspace_manager()
        removed = await workspace_manager.cleanup_workspace(resolved)
    except Exception as e:
        logger.warning("WorkspaceManager cleanup failed for %s: %s", project_id, e)
    if not removed:
        try:
            await asyncio.to_thread(shutil.rmtree, str(resolved))
        except OSError as e:
            raise HTTPException(status_code=500, detail=f"Failed to delete project: {e}")
