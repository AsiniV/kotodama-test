"""Opt-in Chromium → Next.js → FastAPI. Use real UTC timings for two HTTP starts."""
import asyncio
import os
import secrets
import shutil
import socket
from pathlib import Path
from urllib.parse import urlsplit

import bcrypt
import pytest
import uvicorn
from sqlalchemy import select

from backend.main import app
from backend.models.schemas import GenerationTimingSample, User
from backend.schemas.agent_schemas import PlaytestReport
from backend.services.billing_service import BillingService

FRONTEND = os.getenv("KOTODAMA_PROMPT_UI_URL", "").rstrip("/")
CHROMIUM = shutil.which("chromium")
pytestmark = pytest.mark.skipif(not FRONTEND or not CHROMIUM, reason="Set KOTODAMA_PROMPT_UI_URL and install Chromium")


@pytest.mark.usefixtures("bearer_for", "offline_audio")
async def test_eta_in_chromium(ownership_db, prepare_generation, web_cli, tmp_path):
    pw = pytest.importorskip("playwright.async_api", reason="Install Playwright for the live browser test")
    artifacts = Path(os.getenv("KOTODAMA_ETA_ARTIFACTS", tmp_path))
    artifacts.mkdir(parents=True, exist_ok=True)
    password = secrets.token_urlsafe(16)
    async with ownership_db.begin() as db:
        owner = await db.get(User, 1)
        owner.hashed_password = bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=4)).decode()
    await BillingService().change_plan(1, "premium", "signup")

    # Hold the two external calls while Chromium observes normal status polls.
    play, export = asyncio.Event(), asyncio.Event()
    cli = web_cli.side_effect

    async def playtest(config):
        await asyncio.wait_for(play.wait(), 30)
        return PlaytestReport(success=True, stability_score=95)

    async def build(*args):
        await asyncio.wait_for(export.wait(), 30)
        await cli(*args)

    web_cli.side_effect = build
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        backend = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, lifespan="off", access_log=False))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with pw.async_playwright() as playwright:
                browser = await playwright.chromium.launch(executable_path=CHROMIUM)
                page = await browser.new_page(viewport={"width": 1060, "height": 860})
                states = []

                async def proxy_api(route):
                    url = urlsplit(route.request.url)
                    response = await route.fetch(url=backend + url.path + ("?" + url.query if url.query else ""))
                    if "/generation/status/" in url.path:
                        data = await response.json()
                        states.append((data["status"], data["web_export"]["status"], data["estimated_time_seconds"]))
                        print("GET status", *states[-1])
                    await route.fulfill(response=response)

                await page.route("**/api/v1/**", proxy_api)
                await page.goto(FRONTEND + "/")
                await page.get_by_label("Электронная почта").fill("alice@example.org")
                await page.get_by_label("Пароль").fill(password)
                await page.get_by_role("button", name="Войти", exact=True).click()
                print(f"Chromium {browser.version} | real HTTP, SQLite, graph and UTC clock")
                print("Scripted LLM, media, playtest and Web CLI. Playtest and export gated for observation.")
                for name in ("cold", "warm"):
                    play.clear()
                    export.clear()
                    states.clear()
                    prepare_generation(playtest, from_prompt=True)
                    await page.get_by_label("Описание игры").fill("Лесная тропа. Найди дорогу к воротам.")
                    async with page.expect_response("**/api/v1/generation/start-prompt") as start:
                        await page.get_by_role("button", name="Создать игру").click()
                    eta = (await (await start.value).json())["estimated_time_seconds"]
                    print(name, "POST start-prompt", eta)
                    assert eta is None if name == "cold" else eta > 0
                    card = page.get_by_role("article")
                    label = "Оценка времени пока недоступна" if name == "cold" else "До готовности примерно"
                    await pw.expect(card).to_contain_text(label, timeout=15000)
                    await pw.expect(card.get_by_role("button", name="Играть")).to_be_disabled()
                    await card.screenshot(path=artifacts / f"{name}.png")
                    play.set()
                    await pw.expect(card).to_contain_text("Идёт веб-экспорт", timeout=15000)
                    await pw.expect(card).to_contain_text(label)
                    if name == "cold":
                        # Include one additional polling interval in the reference export.
                        await page.wait_for_event("response", lambda r: "/generation/status/" in r.url, timeout=10000)
                    else:
                        await card.screenshot(path=artifacts / "export.png")
                    export.set()
                    await pw.expect(card.get_by_role("link", name="Играть")).to_be_visible(timeout=15000)
                    assert states[-1] == ("completed", "ready", 0)
                    assert all(value is None if name == "cold" else value > 0 for _, _, value in states[:-1])
                    await pw.expect(card).not_to_contain_text(label)
                    if name == "cold":
                        async with ownership_db() as db:
                            print("Reference seconds", await db.scalar(select(GenerationTimingSample.seconds)))
                        await page.get_by_role("main").get_by_role("link", name="Новая игра").click()
                    else:
                        await card.screenshot(path=artifacts / "ready.png")
                await browser.close()
        finally:
            play.set()
            export.set()
            server.should_exit = True
            await task
