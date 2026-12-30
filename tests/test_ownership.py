"""Exercise the mounted routes with real JWTs and persisted owner IDs, offline."""

from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select

from backend.api import export, generation, marketplace
from backend.core import paths
from tests.conftest import fixture_export, fixture_review
from backend.core.config import get_settings
from backend.main import app
from backend.models.schemas import LoreEntry, Project
from backend.services import audio_generator, lore_rag_service
from backend.schemas.agent_schemas import PlaytestReport
from backend.services.billing_service import BillingService
from backend.services.export_service import ExportResult, get_fastlane_service
from backend.services.progress_service import ProgressService

GEN = "/api/v1/generation"
EXPORT = "/api/v1/export"
LORE = "/api/v1/lore"
MARKET = "/api/v1/marketplace"
WIZARD = dict(project_name="My game", text_description="A puzzle", genre="puzzle",
              perspective="top_down", art_style="pixel", scale="small", setting="forest")
ENTRY = {"name": "Guide", "content": "The northern gate", "entry_type": "character", "metadata": {"act": 1}}


@pytest.fixture
async def client(ownership_db, bearer_for, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path))
    monkeypatch.setenv("BILLING_ENABLED", "false")
    get_settings.cache_clear()
    for uid, plan in ((1, "premium"), (2, "diamond"), (3, "diamond")):
        await BillingService().change_plan(uid, plan, "signup")
    progress = ProgressService(db_persist_hook=AsyncMock(), db_load_hook=AsyncMock(return_value=None))
    monkeypatch.setattr(generation, "get_progress_service", lambda: progress)

    get_fastlane_service.cache_clear()

    async def generate(*, wizard_input, user_id, project_id):
        # The worker must see the committed owner before doing any work.
        async with ownership_db() as db:
            assert str(await db.scalar(select(Project.user_id).where(Project.id == project_id))) == user_id
        source = paths.godot_project_path(project_id)
        source.mkdir(parents=True)
        (source / "game.txt").write_text(user_id)
        fixture_review(source)
        return {"success": True, "playtest_report": PlaytestReport(success=True, stability_score=100)}

    async def status(project_id):
        assert (await progress.get_progress(project_id)).project_id == project_id
        return dict(status="running", progress=0, current_stage="designer", attempt_number=1, logs=[project_id])

    monkeypatch.setattr(generation, "get_orchestrator", lambda: Mock(run_generation=generate, get_status=status))
    monkeypatch.setattr(audio_generator, "get_audio_engine", Mock(return_value=object()))
    monkeypatch.setattr(lore_rag_service, "AsyncSessionLocal", ownership_db)
    monkeypatch.setattr(lore_rag_service.LoreRAGService, "generate_embedding", AsyncMock(return_value=[1.0]))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        yield http


async def new_project(client, bearer_for, owner):
    response = await client.post(f"{GEN}/start", json={**WIZARD, "user_id": 1}, headers=bearer_for(owner))
    assert response.status_code == 200, response.text
    return response.json()["project_id"]


@pytest.mark.parametrize("actor", [2, 3], ids=["owner", "admin"])
async def test_project_lifecycle(client, bearer_for, ownership_db, actor, monkeypatch):
    pid = await new_project(client, bearer_for, 2)
    other = await new_project(client, bearer_for, 1)
    headers = bearer_for(actor)
    async with ownership_db() as db:
        assert (await db.get(Project, pid)).user_id == 2

    assert (await client.get(f"{GEN}/status/{pid}", headers=headers)).json()["logs"] == [pid]
    queue = export.get_export_service()

    async def export_project(config):
        job = queue.active_jobs[config.output_path.parent.name]
        config.output_path.parent.mkdir(parents=True, exist_ok=True)
        config.output_path.write_text(f"Export requested by {job.user_id}")
        for suffix, data in ((".js", b"game"), (".wasm", b"\0asm"), (".pck", b"GDPC")):
            config.output_path.with_suffix(suffix).write_bytes(data)
        fixture_export(config.output_path, config.project_path)
        return ExportResult(success=True, platform="web", output_file=config.output_path)

    monkeypatch.setattr(queue, "export_project", export_project)
    response = await client.post(f"{EXPORT}/request", json={"project_id": pid, "platform": "web", "user_id": "1"},
                                 headers=headers)
    if actor == 3:
        assert response.status_code == 404
        response = await client.post(f"{EXPORT}/request", json={"project_id": pid, "platform": "web"},
                                     headers=bearer_for(2))
    assert response.status_code == 200, response.text
    job = response.json()["job_id"]
    assert (paths.project_exports(pid, 2) / job / f"{pid}_web.html").is_file()
    assert (await client.get(f"{EXPORT}/status/{job}", headers=bearer_for(1))).status_code == 404
    for reader in (2, 3):
        assert (await client.get(f"{EXPORT}/status/{job}", headers=bearer_for(reader))).status_code == 200
        download = await client.get(f"{GEN}/{pid}/download?format=web&user_id=1", headers=bearer_for(reader))
        if reader == 2:
            with ZipFile(BytesIO(download.content)) as bundle:
                assert bundle.read(f"{pid}_web.html").decode() == "Export requested by 2"
        else:
            assert download.status_code == 404
    assert (await client.post(f"{GEN}/{pid}/preview", headers=headers)).status_code == (200 if actor == 2 else 404)
    assert (await client.post(f"{GEN}/generate-audio", params={"game_id": pid}, json=[], headers=headers)).status_code == 200
    assert (await client.delete(f"{GEN}/{pid}", headers=headers)).status_code == 200
    assert (await client.get(f"{EXPORT}/status/{job}", headers=headers)).status_code == 404
    assert (await client.get(f"{GEN}/{pid}/download?format=web", headers=headers)).status_code == 404
    assert not paths.project_workspace(pid).exists()
    assert paths.godot_project_path(other).is_dir()


async def test_foreign_project_matches_unknown_before_side_effects(client, bearer_for):
    pid = await new_project(client, bearer_for, 2)
    unknown = str(uuid4())
    for method, url, payload in (
        ("GET", GEN + "/status/{}", None),
        ("GET", GEN + "/{}/download?meta=true&user_id=2", None),
        ("POST", GEN + "/{}/preview", None),
        ("DELETE", GEN + "/{}", None),
        ("POST", GEN + "/generate-audio?game_id={}", []),
        ("POST", EXPORT + "/android/build?project_id={}&user_id=2", None),
        ("POST", EXPORT + "/ios/build?project_id={}", None),
        ("POST", EXPORT + "/request", {"platform": "android", "user_id": "2"}),
        ("POST", EXPORT + "/android/upload?apk_path=/exports/2/{}.apk&package_name=game", None),
        ("POST", EXPORT + "/ios/upload?ipa_path=/exports/2/{}.ipa&bundle_id=game", None),
    ):
        responses = []
        for candidate in (pid, unknown):
            body = {**payload, "project_id": candidate} if isinstance(payload, dict) else payload
            response = await client.request(method, url.format(candidate), json=body, headers=bearer_for(1))
            assert response.status_code == 404, (url, response.text)
            responses.append(response.json())
        assert responses[0] == responses[1]
    assert (paths.godot_project_path(pid) / "game.txt").read_text() == "2"
    assert not (paths.project_workspace(pid) / "builds").exists()
    assert not paths.staging_assets_path(pid).exists()
    assert not paths.exports_dir().exists()


async def test_fastlane_uses_the_authorized_project(client, bearer_for, monkeypatch):
    pid = await new_project(client, bearer_for, 2)
    service = get_fastlane_service(2)
    for platform, suffix, build, upload, store_id in (
        ("android", "apk", "build_android_apk", "upload_to_play_store", "package_name"),
        ("ios", "ipa", "build_ios_ipa", "upload_to_app_store", "bundle_id"),
    ):
        build_task = AsyncMock(return_value=(True, "built"))
        upload_task = AsyncMock(return_value=(True, "uploaded"))
        monkeypatch.setattr(service, build, build_task)
        monkeypatch.setattr(service, upload, upload_task)
        response = await client.post(f"{EXPORT}/{platform}/build", headers=bearer_for(3),
                                     params={"project_id": pid, "user_id": "1"})
        output = paths.project_exports(pid, 2) / f"{pid}.{suffix}"
        assert response.status_code == 404
        build_task.assert_not_awaited()
        response = await client.post(f"{EXPORT}/{platform}/build", headers=bearer_for(2), params={"project_id": pid})
        assert response.json()[f"{suffix}_path"] == str(output)
        assert build_task.await_args.kwargs["project_path"] == paths.godot_project_path(pid)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"signed")
        fixture_export(output, paths.godot_project_path(pid), platform)
        params = {f"{suffix}_path": str(output), store_id: "game"}
        assert (await client.post(f"{EXPORT}/{platform}/upload", params=params, headers=bearer_for(1))).status_code == 404
        assert (await client.post(f"{EXPORT}/{platform}/upload", params=params, headers=bearer_for(3))).status_code == 404
        upload_task.assert_not_awaited()
        assert (await client.post(f"{EXPORT}/{platform}/upload", params=params, headers=bearer_for(2))).status_code == 200
        assert upload_task.await_args.kwargs[f"{suffix}_path"] == output
        output.write_bytes(b"replaced")
        assert (await client.post(f"{EXPORT}/{platform}/upload", params=params, headers=bearer_for(2))).status_code == 403
        upload_task.assert_awaited_once()

    await client.post(f"{EXPORT}/configure/ios", headers=bearer_for(1),
                      params={"apple_id": "alice", "apple_password": "local"})
    assert get_fastlane_service(1).apple_id == "alice"
    assert get_fastlane_service(2).apple_id is None


async def test_administrator_cannot_download_a_pre_auth_workspace(client, bearer_for):
    pid = str(uuid4())
    game = paths.godot_project_path(pid)
    game.mkdir(parents=True)
    (game / "game.txt").write_text("pre-auth project")
    fixture_review(game)
    url = f"{GEN}/{pid}/download?format=source"
    assert (await client.get(url, headers=bearer_for(1))).status_code == 404
    assert (await client.get(url, headers=bearer_for(2))).status_code == 404
    assert (await client.get(url, headers=bearer_for(3))).status_code == 404
    assert (game / "game.txt").is_file()
    assert (await client.delete(f"{GEN}/{pid}", headers=bearer_for(3))).status_code == 200
    assert (await client.get(url, headers=bearer_for(3))).status_code == 404


async def test_pending_export_visibility(client, bearer_for, monkeypatch):
    pid = await new_project(client, bearer_for, 2)
    queue = export.get_export_service()
    monkeypatch.setattr(queue, "process_queue", AsyncMock())
    response = await client.post(f"{EXPORT}/request", headers=bearer_for(2), json={"project_id": pid, "platform": "web"})
    url = f"{EXPORT}/status/{response.json()['job_id']}"
    assert (await client.get(url, headers=bearer_for(1))).status_code == 404
    for reader in (2, 3):
        assert (await client.get(url, headers=bearer_for(reader))).json()["status"] == "pending"


async def test_admin_build_keeps_signing_credentials_out_of_owner_download(client, bearer_for, monkeypatch):
    pid = await new_project(client, bearer_for, 3)
    secret = "test-admin-credential"
    settings = dict(keystore_path="/keys/test", keystore_password=secret, key_alias="game", key_password=secret)
    assert (await client.post(f"{EXPORT}/configure/android", headers=bearer_for(3), params=settings)).status_code == 200

    async def build(*args, cwd, env, **kwargs):
        assert secret.encode() not in (Path(cwd) / "fastlane/Fastfile").read_bytes()
        Path(env["KOTODAMA_APK_PATH"]).write_bytes(b"signed")
        return Mock(returncode=0, communicate=AsyncMock(return_value=(b"", b"")))

    launch = AsyncMock(side_effect=build)
    monkeypatch.setattr("backend.services.export_service.asyncio.create_subprocess_exec", launch)
    result = await client.post(f"{EXPORT}/android/build", headers=bearer_for(3), params={"project_id": pid})
    assert result.status_code == 200, result.text
    assert launch.await_args.kwargs["env"]["KOTODAMA_KEY_PASSWORD"] == secret
    result = await client.get(f"{GEN}/{pid}/download?format=source", headers=bearer_for(3))
    with ZipFile(BytesIO(result.content)) as source:
        assert "fastlane/Fastfile" not in source.namelist()
        assert source.read("game.txt") == b"3"
        assert all(secret.encode() not in source.read(name) for name in source.namelist())


async def test_lore_collection_and_entry_ownership(client, bearer_for, ownership_db):
    async def create(owner):
        response = await client.post(f"{LORE}/collections", headers=bearer_for(owner),
                                     json={"name": f"World {owner}", "user_id": 1})
        assert response.status_code == 200, response.text
        return response.json()["collection_id"]

    alice, bob = await create(1), await create(2)
    url = f"{LORE}/collections/{bob}"
    added = await client.post(url + "/entries", headers=bearer_for(2), json=ENTRY)
    assert added.status_code == 200, added.text
    entry_id = added.json()["id"]
    for method, endpoint, body in (
        ("GET", url, None), ("DELETE", url, None), ("POST", url + "/entries", ENTRY),
        ("GET", url + "/entries", None), ("DELETE", f"{url}/entries/{entry_id}", None),
        ("POST", url + "/search", {"query": "gate"}), ("POST", f"{LORE}/vectorize/{bob}", None),
        ("POST", f"{GEN}/start", {**WIZARD, "lore_collection_id": bob}),
        ("DELETE", f"{LORE}/collections/{alice}/entries/{entry_id}", None),
    ):
        res = await client.request(method, endpoint, json=body, headers=bearer_for(1))
        assert res.status_code == 404, (endpoint, res.text)
    for actor, visible in ((1, [alice]), (2, [bob]), (3, [alice, bob])):
        result = await client.get(f"{LORE}/collections", headers=bearer_for(actor))
        assert [row["id"] for row in result.json()] == visible
    async with ownership_db.begin() as db:
        (await db.get(LoreEntry, entry_id)).embedding = [1.0]
    for actor in (2, 3):
        data = (await client.get(url, headers=bearer_for(actor))).json()
        assert data["user_id"] == 2 and data["entries"][0]["metadata"] == ENTRY["metadata"]
        result = await client.post(url + "/search", json={"query": "gate"}, headers=bearer_for(actor))
        assert result.json()[0]["entry_id"] == entry_id
    assert (await client.delete(url + f"/entries/{entry_id}", headers=bearer_for(3))).status_code == 200
    assert (await client.delete(url, headers=bearer_for(3))).status_code == 200
    assert (await client.get(url, headers=bearer_for(2))).status_code == 404


async def test_anonymous_requires_bearer_on_every_route(client):
    from fastapi.routing import APIRoute

    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        if not route.path.startswith((GEN + "/", EXPORT + "/", LORE + "/")) and route.path != MARKET + "/{module_id}/download":
            continue
        url = route.path_format.format(
            project_id=uuid4(), run_id=uuid4(), job_id=uuid4(), collection_id=1, entry_id=1, module_id="module",
        )
        for method in route.methods:
            result = await client.request(method, url)
            assert result.status_code == 401, (method, url, result.text)
            assert result.headers["www-authenticate"] == "Bearer"


async def test_marketplace_download_uses_bearer_identity(client, bearer_for, monkeypatch):
    download = AsyncMock(return_value=(True, "ok"))
    monkeypatch.setattr(marketplace.MarketplaceService, "download_module", download)
    result = await client.post(f"{MARKET}/module/download?user_id=1", headers=bearer_for(2))
    assert result.status_code == 200
    download.assert_awaited_once_with("module", "2")


async def test_library_tracks_created_games_across_sessions_and_removes_deleted_games(client, bearer_for):
    project = await new_project(client, bearer_for, 1)
    await new_project(client, bearer_for, 2)
    url = "/api/v1/auth/me?include_projects=true"
    assert (await client.get(url)).status_code == 401
    assert (await client.get(url, headers=bearer_for(3))).json()["projects"] == []
    headers = bearer_for(1)
    assert (await client.get(url, headers=headers)).json()["projects"] == [
        {"id": project, "name": WIZARD["project_name"], "genre": WIZARD["genre"]}
    ]
    assert (await client.delete(f"{GEN}/{project}", headers=headers)).status_code == 200
    assert (await client.get(url, headers=headers)).json()["projects"] == []
