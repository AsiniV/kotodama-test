"""
Export API Routes

Endpoints for game export operations:
- Export to Web
- Export to Android (APK)
- Export to iOS (IPA)
- Export job status
"""

import asyncio
import uuid
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import update

from backend.api.auth import Database
from backend.api.ownership import CurrentUser, confirm_delivery, project_owner_id, require_grant
from backend.api.preview import require_owner
from backend.core import paths
from backend.services import delivery
from backend.services.generated_policy import ContentHoldError
from backend.models.schemas import ProjectWebBuild
from backend.services.web_build import snapshot_source
from backend.services.export_service import (
    get_export_service,
    get_fastlane_service,
    GodotExportService,
    FastlaneExportService,
    ExportConfig,
    ExportJob,
    web_job,
)

# Phase 8 fix: no prefix here -- main.py mounts this router under
# "/api/v1/export"; repeating it on the APIRouter produced doubled paths
# like /api/v1/export/api/v1/export/request.
router = APIRouter(tags=["export"])


def export_queue() -> GodotExportService:
    return get_export_service()


def signing_service(user: CurrentUser) -> FastlaneExportService:
    return get_fastlane_service(user.id)


class ExportRequest(BaseModel):
    """Request to export a project."""
    project_id: str
    platform: Literal["web", "android", "ios", "windows", "macos", "linux"]
    preset_name: str = "Web"
    debug: bool = False
    timeout_seconds: int = 300
    run_id: str | None = None


class ExportResponse(BaseModel):
    """Response from export request."""
    job_id: str
    run_id: str | None = None
    status: str
    message: str


class ExportStatusResponse(BaseModel):
    """Response with export job status."""
    job_id: str
    run_id: str | None = None
    status: Literal["pending", "running", "completed", "failed"]
    progress_percent: float = 0.0
    result: dict | None = None
    error_message: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


async def export_grant(project_id: str, user: CurrentUser, db: Database) -> delivery.Grant:
    owner = await require_owner(project_id, user, db)
    build = await db.get(ProjectWebBuild, project_id)
    if build and build.status in {"blocked", "waiting"}:
        raise HTTPException(409, "No completed run available for export")
    grant = require_grant(project_id, owner, build.run_id if build else None)
    await confirm_delivery(db, grant)
    return grant


@router.post("/request", response_model=ExportResponse)
async def request_export(
    request: ExportRequest,
    background_tasks: BackgroundTasks,
    user: CurrentUser,
    db: Database,
    service: GodotExportService = Depends(export_queue),
):
    """Request a game export."""
    grant = await export_grant(request.project_id, user, db)
    owner_id = grant.owner
    if request.platform == "web":
        current = await db.get(ProjectWebBuild, request.project_id)
        run_id = current.run_id if current else None
        if request.run_id is not None and request.run_id != run_id:
            raise HTTPException(409, "The project has a newer run")
        job = web_job(request.project_id, owner_id, user.id, run_id, preset_name=request.preset_name,
                      debug=request.debug, timeout_seconds=request.timeout_seconds)
        job.config.grant = grant
        if current:
            needs_snapshot = current.job_id is None
            # Compare both IDs so concurrent retries and delayed requests cannot take over.
            claimed = await db.execute(update(ProjectWebBuild).where(
                ProjectWebBuild.project_id == request.project_id, ProjectWebBuild.run_id == run_id,
                ProjectWebBuild.job_id == current.job_id, ProjectWebBuild.status.in_(("failed", "ready")),
            ).values(job_id=job.job_id, status="exporting"))
            if not claimed.rowcount:
                raise HTTPException(409, "No completed run available for export")
            if needs_snapshot:
                # A failed initial copy left no job. The row update excludes an edit until commit.
                try:
                    await asyncio.to_thread(grant.source, paths.godot_project_path(request.project_id))
                    await asyncio.to_thread(snapshot_source, request.project_id, run_id)
                except ContentHoldError as exc:
                    raise HTTPException(403, str(exc)) from None
                except (OSError, ValueError) as exc:
                    raise HTTPException(503, "Web export source unavailable") from exc
            await db.commit()
        if not await service.queue_web_job(job):
            raise HTTPException(503, "Web queue unavailable")
        background_tasks.add_task(service.process_queue)
        return ExportResponse(job_id=job.job_id, run_id=run_id, status="pending", message="Web export queued")

    # Generate unique job ID
    job_id = str(uuid.uuid4())
    
    # Create output path (canonical layout: {workspace_root}/exports/...)
    output_dir = paths.project_exports(request.project_id, owner_id)
    output_file = output_dir / f"{request.project_id}_{request.platform}"
    
    if request.platform == "android":
        output_file = output_file.with_suffix(".apk")
    elif request.platform == "ios":
        output_file = output_file.with_suffix(".ipa")
    elif request.platform == "windows":
        output_file = output_file.with_suffix(".exe")
    elif request.platform == "macos":
        output_file = output_file.with_suffix(".app")
    elif request.platform == "linux":
        output_file = output_file.with_suffix(".x86_64")
    
    # Create export config
    config = ExportConfig(
        project_path=paths.godot_project_path(request.project_id), grant=grant,
        output_path=output_file,
        preset_name=request.preset_name,
        platform=request.platform,  # type: ignore
        debug=request.debug,
        timeout_seconds=request.timeout_seconds,
    )
    
    # Create export job
    job = ExportJob(
        job_id=job_id,
        user_id=str(user.id),
        project_id=request.project_id,
        config=config,
    )
    
    # Queue the job
    await service.queue_export(job)
    
    # Start processing in background
    background_tasks.add_task(service.process_queue, max_concurrent=2)
    
    return ExportResponse(
        job_id=job_id,
        status="pending",
        message=f"Export job queued for {request.platform} platform",
    )


@router.get("/status/{job_id}", response_model=ExportStatusResponse)
async def get_export_status(
    job_id: str,
    user: CurrentUser,
    db: Database,
    service: GodotExportService = Depends(export_queue),
):
    """Get status of an export job."""
    job = service.get_job_status(job_id)
    
    if not job:
        raise HTTPException(status_code=404, detail="Export job not found")
    
    try:
        owner = await project_owner_id(job.project_id, user, db)
    except HTTPException as exc:
        if exc.status_code == 404:
            raise HTTPException(404, "Export job not found") from None
        raise

    result_dict = None
    if job.result and owner == user.id:
        if job.result.success:
            grant = await export_grant(job.project_id, user, db)
            await confirm_delivery(db, grant, job.job_id if job.config.platform == "web" else None)
            try:
                await asyncio.to_thread(grant.files, job.config.output_path, job.config.platform)
            except ContentHoldError as exc:
                raise HTTPException(403, str(exc)) from None
        result_dict = {
            "success": job.result.success,
            "platform": job.result.platform,
            "output_file": job.config.output_path.name if job.result.success else None,
            "file_size_bytes": job.result.file_size_bytes,
            "duration_seconds": job.result.duration_seconds,
            "godot_version": job.result.godot_version,
        }
    
    # Calculate progress
    progress = 0.0
    if job.status == "pending":
        progress = 0.0
    elif job.status == "running":
        progress = 50.0  # Estimate
    elif job.status == "completed":
        progress = 100.0
    elif job.status == "failed":
        progress = 0.0
    
    return ExportStatusResponse(
        job_id=job_id,
        run_id=job.run_id,
        status=job.status,  # type: ignore
        progress_percent=progress,
        result=result_dict,
        error_message="Export failed" if job.result and not job.result.success else None,
        created_at=job.created_at,
        completed_at=job.completed_at,
    )


@router.post("/android/build")
async def build_android_apk(
    project_id: str,
    grant: delivery.Grant = Depends(export_grant),
    version_code: int = 1,
    version_name: str = "1.0.0",
    service: FastlaneExportService = Depends(signing_service),
):
    """Build signed Android APK using Fastlane."""
    project_path = paths.godot_project_path(project_id)
    output_path = paths.project_exports(project_id, grant.owner) / f"{project_id}.apk"
    
    success, message = await service.build_android_apk(
        project_path=project_path,
        output_path=output_path, grant=grant,
        version_code=version_code,
        version_name=version_name,
    )
    
    if not success:
        raise HTTPException(status_code=400, detail=message)
    
    return {"success": True, "message": message, "apk_path": str(output_path)}


@router.post("/ios/build")
async def build_ios_ipa(
    project_id: str,
    grant: delivery.Grant = Depends(export_grant),
    scheme: str = "Game",
    workspace: Optional[str] = None,
    service: FastlaneExportService = Depends(signing_service),
):
    """Build signed iOS IPA using Fastlane."""
    project_path = paths.godot_project_path(project_id)
    output_path = paths.project_exports(project_id, grant.owner) / f"{project_id}.ipa"
    
    if workspace is not None and not (project_path / workspace).resolve().is_relative_to(project_path):
        raise HTTPException(404, "Workspace not found")
    success, message = await service.build_ios_ipa(
        project_path=project_path,
        output_path=output_path, grant=grant,
        scheme=scheme,
        workspace=workspace,
    )
    
    if not success:
        raise HTTPException(status_code=400, detail=message)
    
    return {"success": True, "message": message, "ipa_path": str(output_path)}


async def upload_artifact(
    raw_path: str, platform: str, suffix: str, user: CurrentUser, db: Database,
) -> tuple[Path, delivery.Grant]:
    path = Path(raw_path)
    project_id = path.stem.removesuffix(f"_{platform}")
    grant = await export_grant(project_id, user, db)
    directory = paths.project_exports(project_id, grant.owner)
    # Accept build and queue output names, plus the earlier Fastlane layout.
    allowed = (directory / f"{project_id}{suffix}", directory / f"{project_id}_{platform}{suffix}",
               directory.parent / f"{project_id}{suffix}")
    if path not in allowed or path.resolve() != path:
        raise HTTPException(404, "Export artifact not found")
    try:
        await asyncio.to_thread(grant.files, path, platform)
    except ContentHoldError as exc:
        raise HTTPException(403, str(exc)) from None
    await confirm_delivery(db, grant)
    return path, grant


@router.post("/android/upload")
async def upload_to_play_store(
    apk_path: str,
    package_name: str,
    user: CurrentUser,
    db: Database,
    track: Literal["internal", "alpha", "beta", "production"] = "internal",
    service: FastlaneExportService = Depends(signing_service),
):
    """Upload APK to Google Play Store."""
    path, grant = await upload_artifact(apk_path, "android", ".apk", user, db)
    success, message = await service.upload_to_play_store(
        apk_path=path, grant=grant,
        package_name=package_name,
        track=track,
    )
    
    if not success:
        raise HTTPException(status_code=400, detail=message)
    
    return {"success": True, "message": message}


@router.post("/ios/upload")
async def upload_to_app_store(
    ipa_path: str,
    bundle_id: str,
    user: CurrentUser,
    db: Database,
    service: FastlaneExportService = Depends(signing_service),
):
    """Upload IPA to Apple App Store."""
    path, grant = await upload_artifact(ipa_path, "ios", ".ipa", user, db)
    success, message = await service.upload_to_app_store(
        ipa_path=path, grant=grant,
        bundle_id=bundle_id,
    )
    
    if not success:
        raise HTTPException(status_code=400, detail=message)
    
    return {"success": True, "message": message}


@router.post("/configure/android")
async def configure_android_export(
    keystore_path: str,
    keystore_password: str,
    key_alias: str,
    key_password: str,
    service: FastlaneExportService = Depends(signing_service),
):
    """Configure Android signing credentials."""
    service.configure_android(
        keystore_path=Path(keystore_path),
        keystore_password=keystore_password,
        key_alias=key_alias,
        key_password=key_password,
    )
    
    return {"success": True, "message": "Android credentials configured"}


@router.post("/configure/ios")
async def configure_ios_export(
    apple_id: str,
    apple_password: str,
    app_store_connect_api_key: Optional[str] = None,
    service: FastlaneExportService = Depends(signing_service),
):
    """Configure iOS signing credentials."""
    service.configure_ios(
        apple_id=apple_id,
        apple_password=apple_password,
        app_store_connect_api_key=app_store_connect_api_key,
    )
    
    return {"success": True, "message": "iOS credentials configured"}
