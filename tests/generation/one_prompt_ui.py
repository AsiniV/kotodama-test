"""Opt-in Chromium → Next.js → isolated FastAPI and the Phase 35a graph."""
import os
import secrets
import shutil
from pathlib import Path
from unittest.mock import AsyncMock
from urllib.parse import urlsplit
from uuid import uuid4

import bcrypt
import httpx
import pytest

from backend.main import app
from backend.models.schemas import Project, User
from backend.schemas.agent_schemas import PlaytestReport
from backend.services.billing_service import BillingService

FRONTEND = os.getenv("KOTODAMA_PROMPT_UI_URL", "").rstrip("/")
CHROMIUM = shutil.which("chromium")
pytestmark = pytest.mark.skipif(not FRONTEND or not CHROMIUM, reason="Set KOTODAMA_PROMPT_UI_URL and install Chromium")


@pytest.mark.usefixtures("bearer_for", "offline_audio")
async def test_one_prompt_in_chromium(ownership_db, install_fake_llm, prepare_generation):
    pw = pytest.importorskip("playwright.async_api", reason="Install Playwright for the live browser test")
    password = secrets.token_urlsafe(16)
    async with ownership_db.begin() as db:
        owner = await db.get(User, 1)
        owner.hashed_password = bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=4)).decode()
        db.add(Project(id=str(uuid4()), name="Другая игра", user_id=1))

    text = "  Лесная тропа\nНайди указатель и открой ворота в лесу.  "
    starts, statuses = [], []
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as api, \
            pw.async_playwright() as playwright:
        async def route_api(route):
            request = route.request
            url = urlsplit(request.url)
            headers = await request.all_headers()
            response = await api.request(
                request.method, url.path + ("?" + url.query if url.query else ""),
                headers={k: v for k, v in headers.items() if k in {"authorization", "content-type"}},
                content=request.post_data_buffer,
            )
            if url.path.startswith("/api/v1/generation/start"):
                starts.append((url.path, request.post_data_json, response.status_code))
            if url.path.startswith("/api/v1/generation/status/"):
                statuses.append(url.path)
            await route.fulfill(status=response.status_code, content_type="application/json", body=response.content)

        browser = await playwright.chromium.launch(executable_path=CHROMIUM)
        try:
            page = await browser.new_page(viewport={"width": 1280, "height": 720})
            await page.route("**/api/v1/**", route_api)
            await page.goto(FRONTEND + "/")
            await page.get_by_label("Электронная почта").fill("alice@example.org")
            await page.get_by_label("Пароль").fill(password)
            await page.get_by_role("button", name="Войти", exact=True).click()
            field = page.get_by_role("textbox", name="Описание игры")
            submit = page.get_by_role("button", name="Создать игру")
            error = page.get_by_role("main").get_by_role("alert")
            await pw.expect(page.get_by_role("textbox")).to_have_count(1)
            await pw.expect(submit).to_be_disabled()
            await field.fill(" \n ")
            await pw.expect(submit).to_be_disabled()
            assert not starts
            await field.fill(text)
            if artifacts := os.getenv("KOTODAMA_PROMPT_ARTIFACTS"):
                await page.screenshot(path=Path(artifacts) / "form.png")

            await submit.click()
            await pw.expect(error).to_have_text("Для генерации нужна активная подписка.")
            await pw.expect(field).to_have_value(text)
            billing = BillingService()
            await billing.change_plan(1, "premium", "signup")
            install_fake_llm([{"scale": "invalid"}])
            await submit.click()
            await pw.expect(error).to_have_text("Invalid game preferences from the model")
            await pw.expect(field).to_have_value(text)
            assert (await billing.get_balance(1))["generation"] == 2

            play = AsyncMock(return_value=PlaytestReport(success=True, stability_score=95))
            prepare_generation(play, from_prompt=True)
            await page.set_viewport_size({"width": 390, "height": 844})
            async with page.expect_response("**/api/v1/generation/start-prompt") as started:
                await submit.dblclick()
            response = await started.value
            project_id = (await response.json())["project_id"]
            await pw.expect(page).to_have_url(f"{FRONTEND}/projects?project={project_id}")
            await pw.expect(page.get_by_role("article")).to_contain_text("Готова", timeout=15000)
            await pw.expect(page.get_by_role("heading", name="Лесная тропа")).to_be_visible()
            async with ownership_db() as db:
                project = await db.get(Project, project_id)
                assert project and project.user_id == 1 and project.description == text
            assert starts == [("/api/v1/generation/start-prompt", {"text_description": text}, code)
                              for code in (402, 502, 200)]
            assert statuses == [f"/api/v1/generation/status/{project_id}"]
            play.assert_awaited_once()
            assert (await billing.get_balance(1))["generation"] == 1
            if artifacts:
                await page.screenshot(path=Path(artifacts) / "status.png")
            print(f"Chromium {browser.version} | 402, 502 kept text | double click: one start, one token")
            print(f"/projects?project={project_id} | GET {statuses[0]} | Готова")

            await page.get_by_role("main").get_by_role("link", name="Новая игра").click()
            await page.get_by_role("link", name="Расширенный режим").click()
            await pw.expect(page).to_have_url(FRONTEND + "/wizard")
            await pw.expect(page.get_by_text("Step 1 of 14")).to_be_visible()
            print("Расширенный режим | /wizard | Step 1 of 14")

            # Exhaust the remaining generation balance without touching edit tokens.
            await billing.adjust_credits(1, "generation", -1, 3, "empty-generation")
            await page.set_viewport_size({"width": 1280, "height": 900})
            for choice in ("Puzzle", "Top Down", "Pixel Art", "Fantasy", "Small Scale", "Keyboard Only",
                           None, None, "Epic", "Full RPG", None, None):
                if choice:
                    await page.get_by_text(choice, exact=True).click()
                await page.get_by_role("button", name="Next", exact=True).click()
            await pw.expect(page.get_by_text("1 токен генерации", exact=True)).to_be_visible()
            await pw.expect(page.get_by_text("1 токен редактирования", exact=True)).to_be_visible()
            if artifacts:
                await page.screenshot(path=Path(artifacts) / "confirmation.png", full_page=True)
            await page.get_by_role("button", name="Next", exact=True).click()
            await page.get_by_label("Название игры").fill("Маяк")
            # S02 holds an empty scene before billing. Exercise the S07 correction
            # path before repeating the original exhausted-token check.
            async with page.expect_response("**/api/v1/generation/start") as held:
                await submit.click()
            refusal = await held.value
            assert refusal.status == 403 and (await refusal.json())["detail"]["reason_code"] == "UNCLEAR_SCENE"
            await pw.expect(error).to_contain_text("Смысл сцены неясен")
            await pw.expect(error).to_be_focused()
            count = len(starts)
            await page.get_by_role("button", name="Уточнить описание").click()
            description = page.get_by_label("Game Description")
            await pw.expect(description).to_have_value("")
            await description.fill("Квест у маяка")
            for _ in range(2):
                await page.get_by_role("button", name="Next", exact=True).click()
            assert len(starts) == count
            await pw.expect(page.get_by_label("Название игры")).to_have_value("Маяк")
            async with page.expect_response("**/api/v1/generation/start") as denied:
                await submit.click()
            response = await denied.value
            assert response.status == 402
            assert starts[-1][1]["genre"] == "puzzle"
            assert starts[-1][1]["quest_complexity"] == "epic"
            assert starts[-1][1]["dialogue_depth"] == "full_rpg"
            detail = (await response.json())["detail"]
            assert detail["code"] == "NO_GENERATION_TOKEN"
            dollars, cents = divmod(detail["addon"]["price_cents"], 100)
            await pw.expect(error).to_have_text(
                f"Нет доступных токенов генерации. Дополнительный токен стоит {dollars},{cents:02d} $."
            )
            await pw.expect(page.get_by_label("Название игры")).to_have_value("Маяк")
            assert await billing.get_balance(1) == {"generation": 0, "edit": 4}
            print(f"/wizard | POST /start 402 | {await error.inner_text()} | 4 edit tokens remain")
            if artifacts:
                await page.screenshot(path=Path(artifacts) / "exhausted.png", full_page=True)
            await page.get_by_role("link", name="Профиль").click()
            await pw.expect(page.get_by_text("Предпросмотр и скачивание", exact=True)).to_be_visible()
            if artifacts:
                await page.screenshot(path=Path(artifacts) / "profile.png", full_page=True)
        finally:
            await browser.close()
