"""Browser playback of published Godot Web bundles."""
import asyncio
import json
import secrets
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials
from jose import jwt
from sqlalchemy.orm import defer

from backend.api.auth import Database, authenticate_token, bearer
from backend.api.ownership import CurrentUser, project_owner_id
from backend.core import paths
from backend.core.config import get_settings
from backend.models.schemas import GenerationJob, ModuleRollback, ProjectWebBuild, User
from backend.schemas.api_schemas import WebExportStatus
from backend.services import generated_policy, release_policy
from backend.services.billing_service import get_billing_service
from backend.services.web_build import complete_bundle, complete_module_bundle, save_key, web_entry

metadata = APIRouter()
assets = APIRouter()
PREVIEW_AUDIENCE = "kotodama-preview"
# The player and embedded document both opt into isolation. This also lets
# a single-thread export run inside the same isolated player page.
PLAYBACK_HEADERS = {
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Embedder-Policy": "require-corp",
    "Cross-Origin-Resource-Policy": "same-site",
    "Cache-Control": "private, no-store",
    "X-Content-Type-Options": "nosniff",
}
WATERMARK = (
    '<div style="position:fixed;bottom:12px;right:12px;z-index:2147483647;'
    'pointer-events:none;background:#18181bcc;color:white;padding:4px 8px;'
    'font:13px sans-serif">Kotodama · Free preview</div>'
)
GAME_MEDIA = {
    ".html": "text/html", ".js": "application/javascript", ".pck": "application/octet-stream",
    ".wasm": "application/wasm", ".png": "image/png", ".ico": "image/x-icon",
    ".svg": "image/svg+xml", ".json": "application/json", ".webmanifest": "application/manifest+json",
    ".css": "text/css",
}
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]


async def require_owner(project_id: str, user: User, db: Database) -> int:
    if await project_owner_id(project_id, user, db) != user.id:
        raise HTTPException(404, "Project not found")
    return user.id


def is_job_id(value: str) -> bool:
    try:
        return str(UUID(value)) == value
    except ValueError:
        return False


def bundle_directory(project_id: str, owner: int, build: str) -> Path:
    scoped = paths.project_exports(project_id, owner)
    if build == "flat":
        return scoped
    if build == "legacy":
        return paths.exports_dir() / project_id
    if is_job_id(build):
        return scoped / build
    raise HTTPException(404, "Build not found")


def published_entries(directory: Path) -> Iterator[Path]:
    # Reject symlinks in any path component, including the owner and job directories.
    if directory.resolve() != directory:
        return
    for html in directory.glob("*.html"):
        if complete_bundle(html) and release_policy.approved(html):
            yield html


def legacy_build(project_id: str, owner: int | None) -> tuple[str, Path] | None:
    scoped = paths.project_exports(project_id, owner)
    candidates = []
    directories = [("flat", scoped), ("legacy", paths.exports_dir() / project_id)]
    if scoped.resolve() == scoped and scoped.is_dir():
        directories.extend((job.name, job) for job in scoped.iterdir() if is_job_id(job.name))
    for build, directory in directories:
        for html in published_entries(directory):
            candidates.append((html.stat().st_mtime_ns, build, html))
    if not candidates:
        return None
    _, build, html = max(candidates)
    return build, html


async def verified_entry(build: ProjectWebBuild, html: Path, db: Database) -> bool:
    if not await asyncio.to_thread(release_policy.approved, html):
        return False
    if build.run_id != build.project_id:
        pin = await db.get(ModuleRollback, build.project_id, options=[defer(ModuleRollback.save_copy)])
        if pin and pin.edit_id == build.run_id:
            return complete_module_bundle(html)
    return complete_bundle(html, check_magic=True)


async def previous_release(
    project_id: str, owner: int | None, db: Database, *, requested: str | None = None,
) -> tuple[WebExportStatus, Path] | None:
    pin = await db.get(ModuleRollback, project_id, options=[defer(ModuleRollback.save_copy)])
    if pin and pin.save_version == 2 and pin.data_key == save_key(project_id):
        if pin.active_job_id and requested in {None, pin.active_job_id}:
            entry = web_entry(project_id, owner, pin.active_job_id)
            if complete_module_bundle(entry) and await asyncio.to_thread(release_policy.approved, entry):
                return WebExportStatus(status="ready", run_id=pin.edit_id, job_id=pin.active_job_id), entry
        entry = web_entry(project_id, owner, pin.job_id)
        valid = complete_bundle(entry, check_magic=True) if pin.run_id == project_id else complete_module_bundle(entry)
        if valid and await asyncio.to_thread(release_policy.approved, entry):
            return WebExportStatus(status="ready", run_id=pin.run_id, job_id=pin.job_id), entry
    return None


async def current_web_build(
    project_id: str, owner: int | None, db: Database, *, fallback: bool = True,
) -> tuple[WebExportStatus, Path | None]:
    build = await db.get(ProjectWebBuild, project_id)
    if build is None:
        legacy = legacy_build(project_id, owner)
        if legacy:
            return WebExportStatus(status="ready", job_id=legacy[0]), legacy[1]
        return WebExportStatus(status="missing"), None

    state = WebExportStatus(status=build.status, run_id=build.run_id, job_id=build.job_id)
    if state.status == "ready":
        html = web_entry(project_id, owner, build.job_id)
        if await verified_entry(build, html, db):
            return state, html
        state.status = "failed"
    if fallback and (prior := await previous_release(project_id, owner, db)):
        return prior
    return state, None


@metadata.post("/{project_id}/preview")
async def open_preview(
    project_id: str, user: CurrentUser, db: Database, credentials: Credentials, response: Response,
    download_only: bool = False, for_edit: bool = False,
):
    owner = await require_owner(project_id, user, db)
    settings = get_settings()
    origin = str(settings.preview_origin).rstrip("/")
    features = await get_billing_service().get_user_features(owner, db)
    download_url = f"/api/v1/generation/{project_id}/download"
    actions = {"download_action": {"type": "download", "url": download_url + "?format=web"}}
    if features["source_code_export"]:
        actions["source_download_action"] = {"type": "download", "url": download_url + "?format=source"}
    response.headers["Cache-Control"] = "private, no-store"
    if download_only:
        return actions
    state, html = await current_web_build(project_id, owner, db)
    if html is None:
        raise HTTPException(501, {"message": "Web build unavailable", "web_export": state.model_dump()})
    build = state.job_id

    # Iframe navigations, workers and asset fetches cannot attach a bearer header.
    # Exchange the validated bearer for a playback-only cookie with the same expiry.
    assert credentials is not None  # CurrentUser already verified this bearer.
    claims = jwt.get_unverified_claims(credentials.credentials)
    playback = {"sub": str(owner), "aud": PREVIEW_AUDIENCE, "exp": claims["exp"]}
    if for_edit:
        # Authorize one project and build, without giving the preview origin a bearer.
        nonce = secrets.token_hex(32)
        playback.update(copy_nonce=nonce, copy_project=project_id, copy_job=build)
        actions.update(copy_nonce=nonce, copy_url=f"{origin}/games/{project_id}/{build}/save-copy")
    ticket = jwt.encode(playback, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    response.set_cookie("kotodama_preview", ticket, path="/games/", httponly=True,
                        secure=settings.preview_origin.scheme == "https", samesite="strict")
    return {
        "success": True, "artifact": html.name, "web_export": state,
        "preview_url": f"{origin}/games/{project_id}/{build}/{quote(html.name)}",
        "watermark": features["watermark"],
        **actions,
    }


@assets.get("/{project_id}/{build}/save-copy")
async def read_save_copy(
    project_id: str, build: str, db: Database, kotodama_preview: Annotated[str | None, Cookie()] = None,
):
    """The preview and Studio have different origins. Reply only on the owner's private channel."""
    if not kotodama_preview:
        raise HTTPException(401, "Playback cookie required")
    user = await authenticate_token(kotodama_preview, db, audience=PREVIEW_AUDIENCE)
    owner = await require_owner(project_id, user, db)
    claims = jwt.get_unverified_claims(kotodama_preview)
    current, _ = await current_web_build(project_id, owner, db)
    if (claims.get("copy_project") != project_id or claims.get("copy_job") != build
            or current.status != "ready" or current.job_id != build or not current.run_id):
        raise HTTPException(404, "Build not found")
    # Match the game's newest-first fork order. A profile may have skipped a release.
    key = save_key(project_id)
    keys = [key]
    if current.run_id != project_id:
        job = await db.get(GenerationJob, current.run_id)
        if not job or job.project_id != project_id or "extension" not in job.wizard:
            raise HTTPException(404, "Build not found")
        revisions = [current.run_id, *(item["run_id"] for item in reversed(job.wizard.get("history", [])))]
        if not all(is_job_id(value) for value in revisions):
            raise HTTPException(404, "Invalid revision")
        keys = [*(f"{key}.{revision}" for revision in revisions), key]
    return HTMLResponse(f"""<script>
    addEventListener("message", event => {{
        if (event.source !== parent || event.data !== "{claims['copy_nonce']}" || !event.ports[0]) return;
        try {{
            let raw = null;
            for (const key of {json.dumps(keys)}) {{
                raw = localStorage.getItem(key) ?? localStorage.getItem(key + ".previous");
                if (raw !== null) break;
            }}
            event.ports[0].postMessage({{raw}});
        }} catch {{ event.ports[0].postMessage({{error: true}}); }}
    }});
    </script>""", headers=PLAYBACK_HEADERS)


@assets.api_route("/{project_id}/{build}/{filename}", methods=["GET", "HEAD"])
async def game_file(
    project_id: str, build: str, filename: str, db: Database, credentials: Credentials,
    kotodama_preview: Annotated[str | None, Cookie()] = None,
    x_preview_offload: Annotated[str | None, Header()] = None,
):
    if credentials:
        user = await authenticate_token(credentials.credentials, db)
    elif kotodama_preview:
        user = await authenticate_token(kotodama_preview, db, audience=PREVIEW_AUDIENCE)
    else:
        raise HTTPException(401, "Bearer token required", headers={"WWW-Authenticate": "Bearer"})
    owner = await require_owner(project_id, user, db)
    current = await db.get(ProjectWebBuild, project_id)
    if not current:
        entries = list(published_entries(bundle_directory(project_id, owner, build)))
    elif current.status == "ready" and build == current.job_id:
        entry = web_entry(project_id, owner, build)
        if not await verified_entry(current, entry, db):
            raise HTTPException(404, "Build not found")
        entries = [entry]
    else:
        prior = await previous_release(project_id, owner, db, requested=build)
        if not prior:
            raise HTTPException(404, "Build not found")
        if build == "previous" and filename == prior[1].name:
            return RedirectResponse(f"../{prior[0].job_id}/{filename}", headers=PLAYBACK_HEADERS)
        if build != prior[0].job_id:
            raise HTTPException(404, "Build not found")
        entries = [prior[1]]
    path = bundle_directory(project_id, owner, build) / filename
    if not entries or path.suffix not in GAME_MEDIA or filename.startswith("."):
        raise HTTPException(404, "Game file not found")
    if path.resolve() != path or not path.is_file():
        raise HTTPException(404, "Game file not found")
    if build in {"flat", "legacy"} and not any(filename.startswith(e.stem + ".") for e in entries):
        raise HTTPException(404, "Game file not found")

    entry = next((e for e in entries if filename.startswith(e.stem + ".")), None)
    if entry is None:
        raise HTTPException(404, "Game file not found")
    try:
        checked = await asyncio.to_thread(release_policy.verified_files, entry, take=filename)
    except generated_policy.ContentHoldError as exc:
        raise HTTPException(403, str(exc)) from None
    data = checked[filename]
    if path.suffix == ".html":
        if path not in entries:
            raise HTTPException(404, "Game file not found")
        if (await get_billing_service().get_user_features(owner, db))["watermark"]:
            html = data.decode("utf-8")
            end = html.lower().rfind("</body>")
            html = html[:end] + WATERMARK + html[end:] if end >= 0 else html + WATERMARK
            return HTMLResponse(html, headers=PLAYBACK_HEADERS)
    # Offloading by path would let nginx reopen different bytes after verification.
    return Response(data, media_type=GAME_MEDIA[path.suffix], headers=PLAYBACK_HEADERS)
