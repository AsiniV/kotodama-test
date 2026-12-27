"""Opt-in prompt → Next.js → FastAPI → Godot bot, Web export and keyboard in Chromium."""
import asyncio
import io
import os
import secrets
import shutil
import socket
from pathlib import Path
from urllib.parse import urlsplit

import bcrypt
import numpy as np
import pytest
import uvicorn
from PIL import Image
from pydantic import HttpUrl

from backend.core import paths
from backend.core.config import get_settings
from backend.main import app
from backend.models.schemas import User
from backend.schemas.agent_schemas import AssetPromptsOutput, GeneratedAsset
from backend.services.billing_service import BillingService

FRONTEND = os.getenv("KOTODAMA_PROMPT_UI_URL", "").rstrip("/")
CHROMIUM = shutil.which("chromium")
WORKER = Path(get_settings().godot_worker_socket).is_socket()
pytestmark = pytest.mark.skipif(
    not (FRONTEND and WORKER and CHROMIUM and shutil.which("ffmpeg")),
    reason="Set KOTODAMA_PROMPT_UI_URL and GODOT_WORKER_SOCKET, install Chromium and FFmpeg",
)


@pytest.fixture
def web_cli(monkeypatch):
    """Override the ownership fixture's offline CLI. Use the actual Compose worker."""
    from backend.services import export_service

    monkeypatch.setattr(export_service, "_export_service", export_service.GodotExportService())


async def player_art(*, workspace_path, **kwargs):
    # Script the art provider's response with the actual Phase 34a player sprite.
    source = Path(__file__).parent / "artifacts/phase-34a/assets/player.png"
    shutil.copyfile(source, workspace_path / paths.STAGING_ASSETS_DIR_NAME / "player.png")
    return AssetPromptsOutput(prompts=[], assets=[GeneratedAsset(
        slot="player", path="assets/player.png", asset_type="sprite", dimensions=(48, 48),
        tags=[], used_in=[], prompt_used="courier", provider="local", generated_at="2026-12-13T00:00:00Z",
    )])


@pytest.mark.usefixtures("bearer_for", "audio_http")
async def test_play_auto_web(ownership_db, prepare_generation, monkeypatch, tmp_path):
    pw = pytest.importorskip("playwright.async_api", reason="Install Playwright for the live browser test")
    artifacts = Path(os.getenv("KOTODAMA_WEB_ARTIFACTS", tmp_path))
    artifacts.mkdir(parents=True, exist_ok=True)
    password = secrets.token_urlsafe(16)
    async with ownership_db.begin() as db:
        owner = await db.get(User, 1)
        owner.hashed_password = bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=4)).decode()
    billing = BillingService()
    await billing.change_plan(1, "premium", "signup")
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_vlm_base_url", "")
    graph = prepare_generation(from_prompt=True)
    graph.art_pipeline.generate_project_assets.side_effect = player_art

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        backend = f"http://{urlsplit(FRONTEND).hostname}:{sock.getsockname()[1]}"
        monkeypatch.setattr(settings, "preview_origin", HttpUrl(backend))
        server = uvicorn.Server(uvicorn.Config(app, lifespan="off", access_log=False))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with pw.async_playwright() as playwright:
                browser = await playwright.chromium.launch(executable_path=CHROMIUM, args=["--enable-unsafe-swiftshader"])
                try:
                    page = await browser.new_page(viewport={"width": 1366, "height": 900})
                    calls, builds = [], []

                    async def proxy_api(route):
                        # Same-origin API proxy to the isolated HTTP server, including Set-Cookie.
                        url = urlsplit(route.request.url)
                        calls.append(url.path)
                        response = await route.fetch(url=backend + url.path + ("?" + url.query if url.query else ""))
                        if "/generation/status/" in url.path:
                            body = await response.json()
                            if not builds or builds[-1] != body["web_export"]:
                                builds.append(body["web_export"])
                                print("GET status", body["status"], builds[-1])
                        if url.path.endswith("/preview"):
                            print("POST preview", response.status, (await response.json())["preview_url"])
                        await route.fulfill(response=response)

                    await page.route("**/api/v1/**", proxy_api)
                    page.on("console", lambda msg: print(msg.text) if "Godot Engine" in msg.text else None)
                    delivered = {}

                    def observe(response):
                        if "/games/" in response.url:
                            delivered[urlsplit(response.url).path] = response.status
                    page.on("response", observe)
                    await page.goto(FRONTEND + "/")
                    await page.get_by_label("Электронная почта").fill("alice@example.org")
                    await page.get_by_label("Пароль").fill(password)
                    await page.get_by_role("button", name="Войти", exact=True).click()
                    text = "Лесная тропа. Проведи героя к воротам."
                    await page.get_by_role("textbox", name="Описание игры").fill(text)
                    print(f"Chromium {browser.version} | {text}")
                    print("Scripted LLM, sprite and audio providers, local SQLite. Real Godot bot, Web export and iframe.")
                    await page.screenshot(path=artifacts / "prompt.png")
                    async with page.expect_response("**/api/v1/generation/start-prompt") as start:
                        await page.get_by_role("button", name="Создать игру").click()
                    run = await (await start.value).json()
                    pid = run["project_id"]
                    await pw.expect(page.get_by_role("button", name="Играть", exact=True)).to_be_disabled(timeout=15000)
                    await pw.expect(page.get_by_text("Идёт веб-экспорт", exact=True)).to_be_visible(timeout=90000)
                    await pw.expect(page.get_by_role("button", name="Играть", exact=True)).to_be_disabled()
                    await page.screenshot(path=artifacts / "exporting.png")
                    play = page.get_by_role("link", name="Играть", exact=True)
                    await pw.expect(play).to_be_visible(timeout=120000)
                    await page.screenshot(path=artifacts / "ready.png")
                    assert builds[0]["status"] == "waiting" and builds[-1]["status"] == "ready"
                    assert {b["run_id"] for b in builds} == {run["run_id"]}
                    job = builds[-1]["job_id"]
                    state = await graph.get_checkpoint_state("1", pid)
                    report = state["playtest_report"]
                    assert state["success"] and report.success and report.frames_rendered == 900
                    assert report.engine_errors == report.module_errors == 0
                    print(f"Godot bot: {report.frames_rendered} frames, score {report.stability_score}, zero errors")
                    await play.click()
                    canvas = page.frame_locator('iframe[title="Игра Godot"]').locator("canvas")
                    await canvas.wait_for(timeout=30000)
                    await canvas.click()
                    await page.wait_for_timeout(3500)
                    await page.screenshot(path=artifacts / "player.png")
                    for suffix in ("html", "js", "wasm", "pck"):
                        path = f"/games/{pid}/{job}/{pid}_web.{suffix}"
                        assert delivered[path] == 200
                        print("GET", path, delivered[path])
                    assert calls.count("/api/v1/generation/start-prompt") == 1
                    assert "/api/v1/export/request" not in calls
                    assert (await billing.get_balance(1))["generation"] == 1

                    async def capture(name):
                        data = await canvas.screenshot(path=artifacts / f"{name}.png")
                        return np.asarray(Image.open(io.BytesIO(data)).convert("RGB"))

                    before = await capture("before")
                    await page.keyboard.down("d")
                    await page.wait_for_timeout(1400)
                    await page.keyboard.up("d")
                    await page.wait_for_timeout(600)
                    after = await capture("after")
                    check_movement(before, after)
                finally:
                    await browser.close()
        finally:
            server.should_exit = True
            await task


def check_movement(before, after):
    # The camera follows the hero. Room edges move left when D moves the hero right.
    def rooms(image):
        red, green, blue = image.transpose(2, 0, 1)
        assert ((red > 180) & (green > 100) & (blue < 120)).sum() > 5  # hero's gold hood
        return (red < 55) & (blue > red + 5)

    first, last = rooms(before), rooms(after)
    assert first.sum() > 1000 and last.sum() > 1000

    def mismatch(dx):
        return np.mean(first[:, 160 + dx:-160 + dx] != last[:, 160:-160])

    shift = min(range(-150, 151), key=mismatch)
    print(f"D held 1.4s | room edges moved {shift}px left | one token | no manual export")
    assert shift > 10 and mismatch(shift) < mismatch(0) / 3
