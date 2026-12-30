"""Browser playback of published Godot Web bundles."""
import asyncio
import json
import secrets
import time
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials
from jose import jwt
from sqlalchemy.orm import defer

from backend.api.auth import Database, authenticate_token, bearer
from backend.api.ownership import CurrentUser, confirm_delivery, project_owner_id, require_grant
from backend.core import paths
from backend.core.config import get_settings
from backend.models.schemas import GenerationJob, ModuleRollback, ProjectWebBuild, User
from backend.schemas.api_schemas import WebExportStatus
from backend.services import delivery, generated_policy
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


def verified_entry(project: str, owner: int | None, run: str | None, html: Path, *, module: bool = False) -> bool:
    try:
        grant = delivery.require(project, owner, run)
        grant.files(html, "web")
        return complete_module_bundle(html) if module else complete_bundle(html, check_magic=True)
    except generated_policy.ContentHoldError:
        return False


def legacy_build(project_id: str, owner: int | None) -> tuple[str, Path] | None:
    try:
        delivery.require(project_id, owner, None)
    except generated_policy.ContentHoldError:
        return None
    scoped = paths.project_exports(project_id, owner)
    candidates = []
    directories = [("flat", scoped), ("legacy", paths.exports_dir() / project_id)]
    if scoped.resolve() == scoped and scoped.is_dir():
        directories.extend((job.name, job) for job in scoped.iterdir() if is_job_id(job.name))
    for build, directory in directories:
        if directory.resolve() == directory:
            for html in directory.glob("*.html"):
                if verified_entry(project_id, owner, None, html):
                    candidates.append((html.stat().st_mtime_ns, build, html))
    if not candidates:
        return None
    _, build, html = max(candidates)
    return build, html


async def previous_release(
    project_id: str, owner: int | None, db: Database, *, requested: str | None = None,
) -> tuple[WebExportStatus, Path] | None:
    pin = await db.get(ModuleRollback, project_id, options=[defer(ModuleRollback.save_copy)])
    build = await db.get(ProjectWebBuild, project_id)
    if pin and build and pin.edit_id == build.run_id and pin.save_version == 2 and pin.data_key == save_key(project_id):
        if (pin.active_job_id and requested in {None, pin.active_job_id}
                and build.status in {"exporting", "failed"}):
            entry = web_entry(project_id, owner, pin.active_job_id)
            if await asyncio.to_thread(verified_entry, project_id, owner, pin.edit_id, entry, module=True):
                state = WebExportStatus(status="ready", run_id=pin.edit_id, job_id=pin.active_job_id)
                return state, entry
        entry = web_entry(project_id, owner, pin.job_id)
        if await asyncio.to_thread(verified_entry, project_id, owner, pin.run_id, entry,
                                   module=pin.run_id != project_id):
            return WebExportStatus(status="ready", run_id=pin.run_id, job_id=pin.job_id), entry
    return None


async def current_web_build(
    project_id: str, owner: int | None, db: Database, *, fallback: bool = True,
) -> tuple[WebExportStatus, Path | None]:
    build = await db.get(ProjectWebBuild, project_id)
    if build is None:
        legacy = await asyncio.to_thread(legacy_build, project_id, owner)
        if legacy:
            return WebExportStatus(status="ready", job_id=legacy[0]), legacy[1]
        return WebExportStatus(status="missing"), None

    state = WebExportStatus(status=build.status, run_id=build.run_id, job_id=build.job_id)
    if state.status == "ready" and not build.job_id:
        state.status = "failed"
    if state.status == "ready":
        html = web_entry(project_id, owner, build.job_id)
        pin = await db.get(ModuleRollback, project_id, options=[defer(ModuleRollback.save_copy)])
        if await asyncio.to_thread(verified_entry, project_id, owner, build.run_id, html,
                                   module=bool(pin and pin.edit_id == build.run_id)):
            return state, html
        state.status = "failed"
    if fallback and (prior := await previous_release(project_id, owner, db)):
        return prior
    return state, None


def ticket_version(project: str, owner: int, state: WebExportStatus, html: Path) -> str:
    try:
        return delivery.require(project, owner, state.run_id).artifact(html, "web")
    except generated_policy.ContentHoldError:
        raise HTTPException(404, "Build not found") from None


def set_ticket(response: Response, playback: dict[str, Any]) -> None:
    settings = get_settings()
    ticket = jwt.encode(playback, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    response.set_cookie("kotodama_preview", ticket, path="/games/", httponly=True,
                        secure=settings.preview_origin.scheme == "https", samesite="strict")


@metadata.post("/{project_id}/preview")
async def open_preview(
    project_id: str, user: CurrentUser, db: Database, credentials: Credentials, response: Response,
    download_only: bool = False, for_edit: bool = False,
) -> dict[str, Any]:
    owner = await require_owner(project_id, user, db)
    settings = get_settings()
    origin = str(settings.preview_origin).rstrip("/")
    features = await get_billing_service().get_user_features(owner, db)
    download_url = f"/api/v1/generation/{project_id}/download"
    actions: dict[str, Any] = {"download_action": {"type": "download", "url": download_url + "?format=web"}}
    if features["source_code_export"]:
        actions["source_download_action"] = {"type": "download", "url": download_url + "?format=source"}
    response.headers["Cache-Control"] = "private, no-store"
    state, html = await current_web_build(project_id, owner, db)
    if html is None:
        raise HTTPException(501, {
            "message": "Сборка недоступна. Если доступ приостановлен, запросите пересмотр.",
            "web_export": state.model_dump(),
        })
    await confirm_delivery(db, require_grant(project_id, owner, state.run_id), state.job_id)
    if download_only:
        return actions
    build = state.job_id

    # Iframe navigations, workers and asset fetches cannot attach a bearer header.
    # Never extend the bearer lifetime. Pre-S06, unscoped playback cookies cannot authorize reads.
    assert credentials is not None  # CurrentUser already verified this bearer.
    claims = jwt.get_unverified_claims(credentials.credentials)
    playback = {"sub": str(owner), "aud": PREVIEW_AUDIENCE, "exp": min(int(claims["exp"]), int(time.time()) + 900),
                "project": project_id, "job": build, "version": ticket_version(project_id, owner, state, html)}
    if for_edit:
        # Authorize one project and build, without giving the preview origin a bearer.
        nonce = secrets.token_hex(32)
        playback.update(copy_nonce=nonce, copy_project=project_id, copy_job=build)
        actions.update(copy_nonce=nonce, copy_url=f"{origin}/games/{project_id}/{build}/save-copy")
    set_ticket(response, playback)
    return {
        "success": True, "artifact": html.name, "web_export": state,
        "preview_url": f"{origin}/games/{project_id}/{build}/{quote(html.name)}",
        "watermark": features["watermark"],
        **actions,
    }


@assets.get("/{project_id}/{build}/save-copy")
async def read_save_copy(
    project_id: str, build: str, db: Database, kotodama_preview: Annotated[str | None, Cookie()] = None,
) -> HTMLResponse:
    """The preview and Studio have different origins. Reply only on the owner's private channel."""
    if not kotodama_preview:
        raise HTTPException(401, "Playback cookie required")
    user = await authenticate_token(kotodama_preview, db, audience=PREVIEW_AUDIENCE)
    owner = await require_owner(project_id, user, db)
    claims = jwt.get_unverified_claims(kotodama_preview)
    if claims.get("copy_project") != project_id or claims.get("copy_job") != build:
        raise HTTPException(404, "Build not found")
    current, html = await current_web_build(project_id, owner, db)
    if (html is None or current.job_id != build or not current.run_id
            or claims.get("version") != ticket_version(project_id, owner, current, html)):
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
    await confirm_delivery(db, require_grant(project_id, owner, current.run_id), build)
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
) -> Response:
    claims = None
    if credentials:
        user = await authenticate_token(credentials.credentials, db)
    elif kotodama_preview:
        user = await authenticate_token(kotodama_preview, db, audience=PREVIEW_AUDIENCE)
        claims = jwt.get_unverified_claims(kotodama_preview)
        if (claims.get("project") != project_id or not claims.get("version")
                or build not in {claims.get("job"), "previous"}):
            raise HTTPException(404, "Build not found")
    else:
        raise HTTPException(401, "Bearer token required", headers={"WWW-Authenticate": "Bearer"})
    owner = await require_owner(project_id, user, db)
    state, entry = await current_web_build(project_id, owner, db)
    if build != state.job_id:
        # The save adapter requests ../previous/ on migration failure. Exchange only a
        # still-current ticket for the explicitly pinned, independently admitted release.
        if claims and build == "previous" and (entry is None or claims["job"] != state.job_id
                       or claims["version"] != ticket_version(project_id, owner, state, entry)):
            raise HTTPException(404, "Build not found")
        if claims and build != "previous" and (entry is None or claims.get("rollback_from") != state.job_id):
            raise HTTPException(404, "Build not found")
        prior = await previous_release(project_id, owner, db, requested=build)
        if not prior or (build == "previous" and prior[0].job_id == state.job_id):
            raise HTTPException(404, "Build not found")
        state, entry = prior
        if build == "previous" and filename == entry.name:
            await confirm_delivery(db, require_grant(project_id, owner, state.run_id), state.job_id)
            response = RedirectResponse(f"../{state.job_id}/{filename}", headers=PLAYBACK_HEADERS)
            if claims:
                set_ticket(response, {"sub": str(owner), "aud": PREVIEW_AUDIENCE, "exp": claims["exp"],
                                      "project": project_id, "job": state.job_id, "rollback_from": claims["job"],
                                      "version": ticket_version(project_id, owner, state, entry)})
            return response
    if not entry or build != state.job_id:
        raise HTTPException(404, "Build not found")
    path = entry.parent / filename
    if (path.suffix not in GAME_MEDIA or filename.startswith(".") or not filename.startswith(entry.stem + ".")
            or path.resolve() != path or not path.is_file() or (path.suffix == ".html" and path != entry)):
        raise HTTPException(404, "Game file not found")
    try:
        grant = delivery.require(project_id, owner, state.run_id)
        checked = await asyncio.to_thread(grant.files, entry, "web", take=filename,
                                          ticket=claims["version"] if claims else None)
    except generated_policy.ContentHoldError:
        raise HTTPException(404, "Build not found") from None
    data = checked[filename]
    watermark = path.suffix == ".html" and (await get_billing_service().get_user_features(owner, db))["watermark"]
    await confirm_delivery(db, grant, build)
    if watermark:
        html = data.decode("utf-8")
        end = html.lower().rfind("</body>")
        html = html[:end] + WATERMARK + html[end:] if end >= 0 else html + WATERMARK
        return HTMLResponse(html, headers=PLAYBACK_HEADERS)
    # Offloading by path would let nginx reopen different bytes after verification.
    return Response(data, media_type=GAME_MEDIA[path.suffix], headers=PLAYBACK_HEADERS)
