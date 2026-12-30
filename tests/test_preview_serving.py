"""Follow the browser's real URLs and cookie through ASGI, with local files and SQLite."""
import os
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from backend.core import paths
from backend.core.config import get_settings
from backend.main import app
from backend.models.schemas import Project, Subscription
from backend.services import media_policy
from backend.services.billing_service import BillingService


@pytest.fixture
async def player(ownership_db, bearer_for, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path))
    monkeypatch.setenv("PREVIEW_ORIGIN", "http://player.test:8084")
    monkeypatch.setenv("PREVIEW_CHECKOUT_URL", "https://checkout.example.org/upgrade")
    get_settings.cache_clear()
    # Only the scripted loader's exact icon is approved in this preview fixture.
    monkeypatch.setitem(media_policy.CATALOG, "web/.icon.png", media_policy.sha(b"index.icon.png"))
    project = str(uuid4())
    async with ownership_db.begin() as db:
        db.add(Project(id=project, name="Forest Lantern", user_id=1))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://player.test") as http:
        yield http, project


def fixture_bytes(name):
    return {"index.pck": b"GDPC", "index.wasm": b"\0asm"}.get(name, b"") + name.encode()


def publish(directory: Path, threads=False):
    directory.mkdir(parents=True)
    (directory / "index.html").write_text(f"<body><script>const GODOT_THREADS_ENABLED = {str(threads).lower()};</script></body>")
    for name in ("index.js", "index.wasm", "index.pck", "index.audio.worklet.js", "index.icon.png"):
        (directory / name).write_bytes(fixture_bytes(name))
    from tests.conftest import fixture_export
    from backend.services import delivery
    parts = directory.relative_to(paths.exports_dir()).parts
    owner, project = (int(parts[0]), parts[1]) if len(parts) > 1 else (1, parts[0])
    source = paths.godot_project_path(project)
    source.mkdir(parents=True, exist_ok=True)
    (source / "project.godot").write_bytes(b"fixture")
    fixture_export(directory / "index.html", source)
    delivery.admit(project, owner, None, source)
    return directory / "index.html"


@pytest.mark.parametrize("threads", [False, True])
async def test_real_bundle_and_free_player(player, bearer_for, threads):
    http, project = player
    job = str(uuid4())
    html = publish(paths.project_exports(project, 1) / job, threads)
    meta = await http.post(f"/api/v1/generation/{project}/preview", headers=bearer_for(1))
    assert meta.status_code == 200, meta.text
    data = meta.json()
    url = f"http://player.test:8084/games/{project}/{job}/index.html"
    assert data["preview_url"] == url and data["watermark"]
    assert data["download_action"] == {"type": "download", "url": f"/api/v1/generation/{project}/download?format=web"}
    assert "HttpOnly" in meta.headers["set-cookie"] and "Path=/games/" in meta.headers["set-cookie"]
    document = await http.get(url)  # Normal iframe navigation carries only the cookie.
    assert document.status_code == 200
    assert "Kotodama · Free preview" in document.text and "GODOT_THREADS_ENABLED" in document.text
    assert "Free preview" not in html.read_text()
    for name, mime in (("index.html", "text/html"), ("index.js", "application/javascript"),
                       ("index.wasm", "application/wasm"), ("index.pck", "application/octet-stream"),
                       ("index.audio.worklet.js", "application/javascript"), ("index.icon.png", "image/png")):
        response = await http.get(httpx.URL(url).join(name))
        assert response.status_code == 200 and response.headers["content-type"].startswith(mime)
        assert response.headers["cross-origin-opener-policy"] == "same-origin"
        assert response.headers["cross-origin-embedder-policy"] == "require-corp"
        assert "no-store" in response.headers["cache-control"]
        if name != "index.html":
            assert response.content == fixture_bytes(name)

    playback_as_bearer = {"Authorization": f"Bearer {http.cookies['kotodama_preview']}"}
    assert (await http.get("/api/v1/auth/me", headers=playback_as_bearer)).status_code == 401


async def test_owner_checks_on_metadata_html_and_sidecars(player, bearer_for, ownership_db):
    http, project = player
    job = str(uuid4())
    publish(paths.project_exports(project, 1) / job)
    meta = f"/api/v1/generation/{project}/preview"
    urls = [("POST", meta), ("GET", f"/games/{project}/{job}/index.html"),
            ("GET", f"/games/{project}/{job}/index.pck"), ("HEAD", f"/games/{project}/{job}/index.wasm")]
    for method, url in urls:
        assert (await http.request(method, url)).status_code == 401
        for other in (2, 3):  # Even an administrator needs to own the preview.
            assert (await http.request(method, url, headers=bearer_for(other))).status_code == 404
    assert (await http.post(meta, headers=bearer_for(1))).status_code == 200
    async with ownership_db.begin() as db:
        (await db.get(Project, project)).user_id = 2
    assert (await http.get(urls[2][1])).status_code == 404


@pytest.mark.parametrize(("plan", "active", "free"), [("premium", True, False), ("diamond", True, False), ("premium", False, True)])
async def test_player_uses_active_plan(player, ownership_db, bearer_for, plan, active, free):
    http, project = player
    service = BillingService()
    await service.change_plan(1, plan, "signup")
    if not active:
        sub = await service.get_user_subscription(1)
        async with ownership_db.begin() as db:
            (await db.get(Subscription, sub.id)).status = "inactive"
    html = publish(paths.project_exports(project, 1) / str(uuid4()))
    data = (await http.post(f"/api/v1/generation/{project}/preview", headers=bearer_for(1))).json()
    assert data["watermark"] is free
    document = await http.get(data["preview_url"])
    if free:
        assert "Free preview" in document.text
    else:
        assert document.content == html.read_bytes()
    assert data["download_action"] == {"type": "download", "url": f"/api/v1/generation/{project}/download?format=web"}
    assert ("source_download_action" in data) == (active and plan == "diamond")


async def test_picks_newest_complete_build_and_pins_its_url(player, bearer_for):
    http, project = player
    root = paths.project_exports(project, 1)
    old = publish(root / str(uuid4()))
    os.utime(old, (10, 10))
    meta = f"/api/v1/generation/{project}/preview"
    first = (await http.post(meta, headers=bearer_for(1))).json()["preview_url"]
    complete = publish(root / str(uuid4()))
    partial = publish(root / str(uuid4()))
    partial.with_suffix(".pck").write_bytes(b"")
    (partial.parent / "export.zip").write_bytes(b"zip")
    current = (await http.post(meta, headers=bearer_for(1))).json()["preview_url"]
    assert str(complete.parent.name) in current and old.parent.name in first
    assert (await http.get(first)).status_code == 404
    assert (await http.get(current)).status_code == 200
    assert (await http.get(current.replace(complete.parent.name, partial.parent.name))).status_code == 404


@pytest.mark.parametrize("layout", ["flat", "legacy"])
async def test_existing_flat_web_bundles(player, bearer_for, layout):
    http, project = player
    directory = paths.project_exports(project, 1) if layout == "flat" else paths.exports_dir() / project
    publish(directory)
    (directory / "mobile.zip").write_bytes(b"other export")
    data = (await http.post(f"/api/v1/generation/{project}/preview", headers=bearer_for(1))).json()
    url = httpx.URL(data["preview_url"])
    assert url.path.endswith(f"/{layout}/index.html")
    assert (await http.get(url.join("index.wasm"))).content == fixture_bytes("index.wasm")
    assert (await http.get(url.join("mobile.zip"))).status_code == 404


async def test_only_owned_regular_files_are_served(player, bearer_for):
    http, project = player
    another = publish(paths.project_exports(project, 2) / str(uuid4()))
    root = paths.project_exports(project, 1)
    root.mkdir(parents=True)
    (root / str(uuid4())).symlink_to(another.parent, target_is_directory=True)
    meta = f"/api/v1/generation/{project}/preview"
    assert (await http.post(meta, headers=bearer_for(1))).status_code == 501
    path = publish(root / str(uuid4()))
    (path.parent / "icon.png").symlink_to(another)
    url = httpx.URL((await http.post(meta, headers=bearer_for(1))).json()["preview_url"])
    assert (await http.get(url.join("icon.png"))).status_code == 404
    assert (await http.get(url.join("missing.js"))).status_code == 404


async def test_nginx_receives_only_authorized_checked_bytes(player, bearer_for):
    http, project = player
    job = str(uuid4())
    html = publish(paths.project_exports(project, 1) / job)
    prefix = f"/games/{project}/{job}"
    headers = {"X-Preview-Offload": "nginx"}
    for user in (None, 2):
        auth = bearer_for(user) if user else {}
        result = await http.get(f"{prefix}/index.wasm", headers={**headers, **auth})
        assert result.status_code == (404 if user else 401)
        assert "x-accel-redirect" not in result.headers
    await http.post(f"/api/v1/generation/{project}/preview", headers=bearer_for(1))
    result = await http.get(f"{prefix}/index.wasm", headers=headers)
    assert "x-accel-redirect" not in result.headers
    assert result.content == html.with_suffix(".wasm").read_bytes()
    document = await http.get(f"{prefix}/index.html", headers=headers)
    assert "x-accel-redirect" not in document.headers and "Free preview" in document.text


@pytest.mark.parametrize("paid", [True, False])
async def test_download_without_bundle(player, ownership_db, bearer_for, paid):
    http, project = player
    if paid:
        await BillingService().change_plan(1, "diamond", "signup")
    url = f"/api/v1/generation/{project}/preview?download_only=true"
    assert (await http.post(url, headers=bearer_for(2))).status_code == 404
    response = await http.post(url, headers=bearer_for(1))
    assert response.status_code == 501 and "download_action" not in response.json()
    assert "set-cookie" not in response.headers
    publish(paths.project_exports(project, 1) / str(uuid4()))
    response = await http.post(url, headers=bearer_for(1))
    action = response.json()["download_action"]
    assert action == {"type": "download", "url": f"/api/v1/generation/{project}/download?format=web"}
    assert ("source_download_action" in response.json()) == paid
    assert "set-cookie" not in response.headers


async def test_thumbnail_uses_final_frame_only_for_authorized_completed_status(player, bearer_for, monkeypatch):
    import base64
    import io
    from unittest.mock import AsyncMock, Mock

    from PIL import Image
    from backend.api import generation

    http, project = player
    run = paths.project_workspace(project) / "playtests/run-example"
    run.mkdir(parents=True)
    for frame, color in [(1, "red"), (120, "blue")]:
        Image.new("RGB", (960, 540), color).save(run / f"frame-{frame}.png")
    from tests.conftest import fixture_review
    source = paths.godot_project_path(project)
    source.mkdir()
    (source / "project.godot").write_bytes(b"fixture")
    fixture_review(source, media_policy.sha((run / "frame-120.png").read_bytes()))
    from backend.services import delivery
    delivery.admit(project, 1, None, source)
    view = dict(status="running", progress=75, current_stage="qa", attempt_number=1, logs=[])
    monkeypatch.setattr(generation, "get_orchestrator", lambda: Mock(get_status=AsyncMock(return_value=view)))
    url = f"/api/v1/generation/status/{project}"
    headers = bearer_for(1)
    params = {"include_thumbnail": "true"}
    assert (await http.get(url, params=params, headers=bearer_for(2))).status_code == 404
    assert "thumbnail" not in (await http.get(url, params=params, headers=headers)).json()
    view.update(status="completed", progress=100)
    assert "thumbnail" not in (await http.get(url, headers=headers)).json()
    thumbnail = (await http.get(url, params=params, headers=headers)).json()["thumbnail"]
    assert thumbnail.startswith("data:image/jpeg;base64,")
    with Image.open(io.BytesIO(base64.b64decode(thumbnail.split(",")[1]))) as image:
        assert image.size == (560, 315)
        assert image.getpixel((0, 0))[2] > 250

    (run / "frame-120.png").write_bytes(b"partial image")
    assert (await http.get(url, params=params, headers=headers)).json()["thumbnail"] is None
    for frame in run.glob("*.png"):
        frame.unlink()
    assert (await http.get(url, params=params, headers=headers)).json()["thumbnail"] is None
