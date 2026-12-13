"""Opt-in Chromium with the production pages, real FastAPI handlers and SQLite."""
import os
import secrets
import shutil
from pathlib import Path
from unittest.mock import AsyncMock
from urllib.parse import urlsplit

import bcrypt
import httpx
import pytest

from backend.main import app
from backend.models.schemas import User
from backend.schemas.agent_schemas import PlaytestReport
from tests.generation import test_durable_generation as durable

api = durable.api
FRONTEND = os.getenv("KOTODAMA_PROMPT_UI_URL", "").rstrip("/")
CHROMIUM = shutil.which("chromium")
pytestmark = pytest.mark.skipif(not FRONTEND or not CHROMIUM, reason="Set KOTODAMA_PROMPT_UI_URL and install Chromium")


async def test_history_in_chromium(api, ownership_db, prepare_generation, tmp_path):
    pw = pytest.importorskip("playwright.async_api", reason="Install Playwright for the live browser test")
    artifacts = Path(os.getenv("KOTODAMA_HISTORY_ARTIFACTS", tmp_path))
    artifacts.mkdir(parents=True, exist_ok=True)
    password = secrets.token_urlsafe(16)
    async with ownership_db.begin() as db:
        for uid in (1, 3):
            user = await db.get(User, uid)
            user.hashed_password = bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=4)).decode()

    runs = []
    pid = None
    for score in (95, 88, 91):
        prepare_generation(AsyncMock(return_value=PlaytestReport(success=True, stability_score=score)))
        path = f"/{pid}/edit" if pid else "/start"
        response = await api.post(durable.GEN + path, json=durable.WIZARD)
        assert response.status_code == 200
        pid = response.json()["project_id"]
        runs.append(response.json()["run_id"])

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client, \
            pw.async_playwright() as playwright:
        async def route_api(route):
            request = route.request
            url = urlsplit(request.url)
            headers = await request.all_headers()
            response = await client.request(
                request.method, url.path + ("?" + url.query if url.query else ""),
                headers={k: v for k, v in headers.items() if k in {"authorization", "content-type"}},
                content=request.post_data_buffer,
            )
            if "/runs" in url.path:
                print(request.method, url.path, response.status_code)
            await route.fulfill(status=response.status_code, content_type="application/json", body=response.content)

        browser = await playwright.chromium.launch(executable_path=CHROMIUM)
        try:
            print(f"Chromium {browser.version} | Next.js, FastAPI ASGI, SQLite and LangGraph")
            print("Scripted model, media, playtest and Web CLI. Generation and two edits:", *runs)
            for name, path in (("alice", "/projects"), ("admin", "/admin")):
                page = await browser.new_page(viewport={"width": 1180, "height": 880})
                await page.route("**/api/v1/**", route_api)
                await page.goto(FRONTEND + path)
                await page.get_by_label("Электронная почта").fill(f"{name}@example.org")
                await page.get_by_label("Пароль").fill(password)
                await page.get_by_role("button", name="Войти", exact=True).click()
                if name == "admin":
                    await page.get_by_role("button", name="Генерации").click()
                await page.get_by_role("button", name="История запусков").click()
                dialog = page.get_by_role("dialog")
                rows = dialog.get_by_role("listitem")
                await pw.expect(rows).to_have_count(3)
                for index, key in enumerate(reversed(runs)):
                    await pw.expect(rows.nth(index)).to_contain_text(key[:8])
                await page.screenshot(path=artifacts / f"{name}-history.png")
                await rows.nth(1).get_by_role("button").click()
                await pw.expect(dialog).to_contain_text(runs[1])
                await pw.expect(dialog).to_contain_text("88/100")
                await pw.expect(dialog).to_contain_text("designer")
                await page.screenshot(path=artifacts / f"{name}-edit.png")
                await dialog.get_by_role("button", name="Все запуски").click()
                await rows.nth(2).get_by_role("button").click()
                await pw.expect(dialog).to_contain_text("95/100")
                await pw.expect(dialog).not_to_contain_text(runs[1])
                print(name, "newest first, opened the first edit (88/100) and generation (95/100)")
                await page.close()
        finally:
            await browser.close()
