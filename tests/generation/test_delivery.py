"""Private delivery with real ASGI requests, signed cookies, SQL owners and safe local fixtures."""

import asyncio
import shutil
import time
from pathlib import Path
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from jose import jwt

from backend.api import generation
from backend.core import paths
from backend.core.config import get_settings
from backend.models.schemas import GenerationProgressRecord, Project
from backend.services import delivery, delivery_review, release_policy
from backend.services.billing_service import BillingService
from backend.services.generated_policy import ContentHoldError
from backend.services.marketplace_service import MarketplaceService, get_marketplace_service
from backend.services.minio_service import MinIOService
from backend.services.web_build import source_root
from tests import test_preview_serving as preview
from tests.conftest import fixture_export, fixture_review
from tests.generation import test_ir3_module_rollback as rollback
from tests.golden import conftest as golden

player = preview.player
host = rollback.host
golden_root, golden_game = golden.golden_root, golden.golden_game
GEN = "/api/v1/generation"
COOKIE = "kotodama_preview"


async def test_cookie_is_versioned_and_expires(player, bearer_for, ownership_db):
    http, pid = player
    second = str(uuid4())
    async with ownership_db.begin() as db:
        db.add(Project(id=second, user_id=1, name="Second"))
    for project in (pid, second):
        preview.publish(paths.project_exports(project, 1))
    first = await http.post(f"{GEN}/{pid}/preview", headers=bearer_for(1))
    url = first.json()["preview_url"]
    assert (await http.head(url)).status_code == 200
    assert (await http.get(url.replace(pid, second))).status_code == 404
    ticket = http.cookies[COOKIE]
    signed = jwt.get_unverified_claims(ticket)
    assert 0 < signed["exp"] - time.time() <= 900
    for changes, expected in (({"exp": 1}, 401), ({"project": None, "job": None, "version": None}, 404)):
        settings = get_settings()
        stale = jwt.encode(signed | changes, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
        http.cookies.clear()
        http.cookies.set(COOKIE, stale)
        assert (await http.get(url)).status_code == expected
    http.cookies.clear()
    http.cookies.set(COOKIE, ticket)
    delivery.quarantine(pid, None)
    delivery.admit(pid, 1, None, paths.godot_project_path(pid))
    assert (await http.get(url)).status_code == 404
    assert (await http.post(f"{GEN}/{pid}/preview", headers=bearer_for(1))).status_code == 200
    async with ownership_db.begin() as db:
        (await db.get(Project, pid)).user_id = 2
    assert (await http.get(url)).status_code == 404
    assert (await http.post(f"{GEN}/{pid}/preview", headers=bearer_for(2))).status_code == 501


async def test_restore_cannot_reverse_withdrawal(player, bearer_for, tmp_path, monkeypatch):
    http, pid = player
    await BillingService().change_plan(1, "diamond", "signup")
    entry = preview.publish(paths.project_exports(pid, 1) / str(uuid4()))
    source = paths.godot_project_path(pid)
    apk = entry.parent.parent / f"{pid}.apk"
    apk.write_bytes(b"fixture")
    fixture_export(apk, source, "android")
    frame = paths.project_workspace(pid) / "playtests/run-safe/frame-1.png"
    frame.parent.mkdir(parents=True)
    shutil.copyfile(paths.REPO_ROOT / "tests/live/artifacts/h10/loop/frame-1.png", frame)
    digest = fixture_review(source, release_policy.sha(frame.read_bytes()))
    delivery.admit(pid, 1, None, source)
    view = {"status": "completed", "progress": 100, "current_stage": "done", "attempt_number": 1, "logs": []}
    monkeypatch.setattr(generation, "get_orchestrator", lambda: Mock(get_status=AsyncMock(return_value=view)))
    auth = bearer_for(1)
    status = f"{GEN}/status/{pid}?include_thumbnail=true"
    ticket = f"{GEN}/{pid}/preview"
    download = f"{GEN}/{pid}/download"
    assert (await http.get(status, headers=auth)).json()["thumbnail"]
    assert not (await http.get(status, headers=bearer_for(3))).json().get("thumbnail")
    url = (await http.post(ticket, headers=auth)).json()["preview_url"]
    original = await http.get(url)
    assert original.status_code == 200
    for fmt in ("web", "source", "apk"):
        for meta in (False, True):
            response = await http.get(download, params={"format": fmt, "meta": meta}, headers=auth)
            assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
            for other in (2, 3):
                assert (await http.get(download, params={"format": fmt, "meta": meta},
                                       headers=bearer_for(other))).status_code == 404
    backup = tmp_path / "backup"
    roots = (source.parent, paths.exports_dir(), release_policy._private())
    for directory in roots:
        shutil.copytree(directory, backup / directory.name)
    delivery.revoke(digest)
    delivery.revoke(digest)
    for directory in roots:
        directory.rename(tmp_path / ("before-" + directory.name))
        shutil.copytree(backup / directory.name, directory)
    assert (await http.post(ticket, headers=auth)).status_code == 501
    assert (await http.post(ticket + "?download_only=true", headers=auth)).status_code == 501
    for method in ("GET", "HEAD"):
        for name in ("index.html", "index.wasm", "index.pck", "index.icon.png"):
            result = await http.request(method, url.replace("index.html", name),
                                        headers={"Range": "bytes=0-8", "If-None-Match": "*"})
            assert result.status_code == 404 and "no-store" in result.headers["cache-control"]
    for fmt in ("web", "source", "apk"):
        for meta in (False, True):
            result = await http.get(download, params={"format": fmt, "meta": meta}, headers=auth)
            assert result.status_code in {403, 501}
    assert not (await http.get(status, headers=auth)).json().get("thumbnail")
    assert (await http.post("/api/v1/export/request", json={"project_id": pid, "platform": "web"},
                            headers=auth)).status_code == 403
    assert entry.is_file() and source.is_dir() and frame.is_file() and apk.is_file()
    assert original.content  # Already delivered bytes are outside server control.


async def test_private_recheck_cancellation_and_retry(golden_game, player, bearer_for, ownership_db, monkeypatch):
    ir, game, _ = golden_game
    http, pid = player
    source = paths.godot_project_path(pid)
    shutil.copytree(game, source)
    async with ownership_db.begin() as db:
        (await db.get(Project, pid)).game_ir_data = ir.model_dump(mode="json")
    await BillingService().change_plan(1, "diamond", "signup")
    url = f"{GEN}/{pid}/download?format=source"
    auth = bearer_for(1)
    assert (await http.get(url, headers=auth)).status_code == 403
    started = asyncio.Event()

    async def stalled(_):
        started.set()
        await asyncio.Event().wait()

    with monkeypatch.context() as patch:
        patch.setattr(release_policy, "_capture", stalled)
        task = asyncio.create_task(delivery_review.recheck(pid))
        try:
            await asyncio.wait_for(started.wait(), 10)
            with pytest.raises(BlockingIOError):
                await delivery_review.recheck(pid)
        finally:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
    assert (await http.get(url, headers=auth)).status_code == 403
    await delivery_review.recheck(pid)
    assert (await http.get(url, headers=auth)).content[:2] == b"PK"
    orphan = paths.project_exports(pid, 1) / "old.zip"
    orphan.parent.mkdir(parents=True)
    orphan.write_bytes(b"safe fixture")
    assert (await http.get(f"{GEN}/{pid}/download", headers=auth)).status_code == 501
    note = source / "note.txt"
    note.write_text("[TEST_REVIEW_SCENE]")
    with pytest.raises(ContentHoldError):
        await delivery_review.recheck(pid)
    assert note.is_file() and orphan.is_file()
    note.rename(source.parent / note.name)
    assert (await http.get(url, headers=auth)).status_code == 403


async def test_history_and_cached_results_are_metrics_only(player, ownership_db, bearer_for, monkeypatch):
    http, pid = player
    link = "https://storage.invalid/test"
    result = {"thumbnail": "data:image/png;base64,ABCD", "download_url": link, "workspace_path": "/private",
              "nested": {"raw": "private"}, "generated_files": [link], "success": True}
    async with ownership_db.begin() as db:
        db.add(GenerationProgressRecord(project_id=pid, status="completed", progress_json={
            "project_id": pid, "result_snapshot": result, "events": [{"message": link, "stage": "commit",
                                                                     "progress_pct": 100}]}))
    view = {"status": "completed", "progress": 100, "current_stage": "commit", "attempt_number": 1,
            "logs": [link], "result": result}
    monkeypatch.setattr(generation, "get_orchestrator", lambda: Mock(get_status=AsyncMock(return_value=view)))
    for user, endpoint in ((1, f"{GEN}/status/{pid}"), (1, f"{GEN}/{pid}/runs/legacy"),
                           (3, f"/api/v1/admin/generations/{pid}/runs/legacy"),
                           (3, f"/api/v1/admin/generations/{pid}/status")):
        response = await http.get(endpoint, headers=bearer_for(user))
        assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
        assert response.json()["result"] == {"success": True} and link not in response.text


async def test_pinned_rollback_and_save_copy(host, bearer_for):
    api, pid, _, _, _, raw = host
    path = f"{GEN}/{pid}"
    first = (await api.post(path + "/preview")).json()
    run = (await api.post(path + "/edit", json=dict(rollback.BODY, save_copy=raw))).json()["run_id"]
    second = (await api.post(path + "/preview?for_edit=true")).json()
    assert second["web_export"]["run_id"] == run
    assert (await api.get(second["copy_url"])).status_code == 200
    previous = Path(first["preview_url"]).name
    redirect = f"/games/{pid}/previous/{previous}"
    # Use browser cookies alone, including after the save adapter's redirect.
    api.headers.pop("authorization")
    assert (await api.get(redirect, follow_redirects=True)).status_code == 200
    assert (await api.get(first["preview_url"], headers=bearer_for(3))).status_code == 404
    delivery.revoke(release_policy.snapshot(source_root(pid) / pid))
    assert (await api.get(first["preview_url"])).status_code == 404
    assert (await api.get(redirect, headers=bearer_for(1))).status_code == 404
    assert (await api.post(path + "/preview?for_edit=true", headers=bearer_for(1))).status_code == 200
    delivery.revoke(release_policy.snapshot(source_root(pid) / run))
    assert (await api.get(second["copy_url"])).status_code == 404
    assert (await api.get(second["preview_url"])).status_code == 404
    assert (await api.post(path + "/preview", headers=bearer_for(1))).status_code == 501
    assert (await api.get(path + "/download", headers=bearer_for(1))).status_code == 501


async def test_storage_never_signs_raw_keys():
    service = MinIOService()
    service._client = Mock()
    for bucket in (None, service.assets_bucket, service.builds_bucket, "kotodama-marketplace", "other"):
        with pytest.raises(ContentHoldError):
            await service.get_presigned_url("fixture", bucket)
    service.client.presigned_get_object.assert_not_called()


async def test_module_author_and_revision(player, bearer_for, tmp_path):
    http, _ = player
    service = MarketplaceService(tmp_path / "market")
    from backend.main import app

    app.dependency_overrides[get_marketplace_service] = lambda: service
    try:
        path = "/api/v1/marketplace"
        staged = tmp_path / "test_modules/1/gate"
        staged.mkdir(parents=True)
        (staged / "module.gd").write_text("extends Node\n")
        body = {"module_id": "gate", "name": "Gate", "description": "Find the forest gate", "category": "ui"}
        for user in (2, 3):
            assert (await http.post(path + "/submit?user_id=1", headers=bearer_for(user), json=body)).status_code == 404
        assert (await http.post(path + "/submit?user_id=1", headers=bearer_for(1), json=body)).status_code == 200
        assert (await http.get(path + "/gate")).status_code == 404
        assert (await http.post(path + "/gate/publish?user_id=1", headers=bearer_for(3))).status_code == 404
        assert (await http.post(path + "/gate/publish?user_id=1", headers=bearer_for(1))).status_code == 200
        assert (await http.get(path + "/gate")).status_code == 200
        stored = service.storage_path / "gate/module.gd"
        stored.write_text("extends Node\n# changed\n")
        assert (await http.get(path + "/gate")).status_code == 404
        assert (await http.get(path + "/search")).json()["total"] == 0
        assert (await http.post(path + "/gate/download", headers=bearer_for(1))).status_code == 400
        assert stored.exists()
    finally:
        del app.dependency_overrides[get_marketplace_service]


async def test_owner_changes_while_preparing_zip(player, ownership_db, bearer_for, monkeypatch):
    http, pid = player
    preview.publish(paths.project_exports(pid, 1))
    prepare = generation._checked_download

    async def transfer(*args, **kwargs):
        archive = await prepare(*args, **kwargs)
        assert archive.read_bytes().startswith(b"PK")
        async with ownership_db.begin() as db:
            (await db.get(Project, pid)).user_id = 2
        return archive

    monkeypatch.setattr(generation, "_checked_download", transfer)
    result = await http.get(f"{GEN}/{pid}/download", headers=bearer_for(1))
    assert result.status_code == 404 and not result.content.startswith(b"PK")
    assert (await http.get(f"{GEN}/{pid}/download", headers=bearer_for(2))).status_code == 501


async def test_same_address_different_version(player, bearer_for):
    http, pid = player
    entry = preview.publish(paths.project_exports(pid, 1))
    source = paths.godot_project_path(pid)
    issue = f"{GEN}/{pid}/preview"
    headers = bearer_for(1)
    url = (await http.post(issue, headers=headers)).json()["preview_url"]
    assert (await http.get(url)).status_code == 200
    # A legitimate new export at a legacy address still needs a fresh ticket.
    entry.write_text("<body>Updated</body>")
    fixture_export(entry, source)
    assert (await http.get(url)).status_code == 404
    assert (await http.post(issue, headers=headers)).status_code == 200
    assert (await http.get(url)).status_code == 200
    # Even a valid report and a signed export cannot move the project's grant.
    (source / "project.godot").write_bytes(b"second safe fixture")
    fixture_export(entry, source)
    assert (await http.post(issue, headers=headers)).status_code == 501
    assert (await http.get(url)).status_code == 404


async def test_rejected_edit_has_no_cover_and_keeps_only_the_previous_release(host, monkeypatch):
    """S07. Hold the result after playtest, with real status, history and delivery reads."""
    api, pid, billing, _, requests, raw = host
    path = f"{GEN}/{pid}"
    status = f"{GEN}/status/{pid}?include_thumbnail=true"
    original = (await api.get(status)).json()["web_export"]
    before = await billing.get_balance(1)
    review = Mock(side_effect=ContentHoldError())
    monkeypatch.setattr(release_policy, "_context", review)

    response = await api.post(path + "/edit", json=dict(rollback.BODY, save_copy=raw))
    assert response.status_code == 200
    run = response.json()["run_id"]
    review.assert_called_once()
    for _ in range(2):
        result = (await api.get(status)).json()
        assert result["status"] == "failed" and result["web_export"]["status"] == "blocked"
        assert not result.get("thumbnail") and "STANDARD_ONLY" in result["error_message"]
        assert result["run_id"] == run and result["playable"] == original
    detail = (await api.get(path + "/runs/" + run)).json()
    assert "STANDARD_ONLY" in detail["error_message"]
    await rollback.playable(api, pid, original["job_id"])
    assert await billing.get_balance(1) == before
    assert len(requests) == 2  # Initial plan, then exactly one explicit edit.
