"""Opt-in Chromium with the built wizard, mounted FastAPI routes and temporary SQLite."""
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
from backend.models.schemas import Project, User
from backend.schemas.agent_schemas import PlaytestReport
from backend.services.billing_service import BillingService

FRONTEND = os.getenv("KOTODAMA_WIZARD_UI_URL", "").rstrip("/")
CHROMIUM = shutil.which("chromium")
pytestmark = pytest.mark.skipif(not FRONTEND or not CHROMIUM,
                                reason="Set KOTODAMA_WIZARD_UI_URL and install Chromium")
COLLECTIONS = "/api/v1/lore/collections"
START = "/api/v1/generation/start"


@pytest.mark.usefixtures("offline_audio")
async def test_custom_lore_in_chromium(ownership_db, bearer_for, prepare_generation):
    pw = pytest.importorskip("playwright.async_api", reason="Install Playwright for the live browser test")
    password = secrets.token_urlsafe(16)
    async with ownership_db.begin() as db:
        owner = await db.get(User, 1)
        owner.hashed_password = bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=4)).decode()
    await BillingService().change_plan(1, "premium", "signup")
    play = AsyncMock(return_value=PlaytestReport(success=True, stability_score=95))
    graph = prepare_generation(play)
    artifacts = os.getenv("KOTODAMA_WIZARD_ARTIFACTS")
    draft = "Find the beacon.\nReturn at dawn."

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
            await route.fulfill(status=response.status_code, content_type="application/json", body=response.content)

        other = await api.post(COLLECTIONS, headers=bearer_for(2), json={"name": "Private archive"})
        foreign_id = other.json()["collection_id"]
        browser = await playwright.chromium.launch(executable_path=CHROMIUM)
        try:
            page = await browser.new_page(viewport={"width": 1280, "height": 900})
            await page.route("**/api/v1/**", route_api)
            await page.goto(FRONTEND + "/wizard")
            await page.get_by_text("Step 1 of 14").wait_for()
            next_step = page.get_by_role("button", name="Next", exact=True)
            previous = page.get_by_role("button", name="Previous", exact=True)
            for choice in ("Puzzle", "Top Down", "Pixel Art", "Fantasy", "Small Scale", "Keyboard Only",
                           None, None, None, None):
                if choice:
                    await page.get_by_text(choice, exact=True).click()
                await next_step.click()
            await next_step.click()
            description = page.get_by_label("Game Description")
            await description.fill(draft)
            await previous.click()
            custom = page.get_by_role("button", name="Create Custom Lore Universe")
            dialog = page.get_by_role("dialog", name="Lore Library")
            await custom.click()
            await dialog.get_by_label("Электронная почта").fill("alice@example.org")
            await dialog.get_by_label("Пароль").fill(password)
            await dialog.get_by_role("button", name="Войти", exact=True).click()
            await pw.expect(dialog).to_contain_text("No collections yet")
            await dialog.get_by_label("Collection name").fill("Lantern Coast")
            await dialog.get_by_label("Description (optional)").fill("Lighthouses guide the fishing fleet home.")
            # Drop just the first POST at the browser. The retry goes to the mounted API.
            create = dialog.get_by_role("button", name="Create and select")
            await page.route("**" + COLLECTIONS, lambda route: route.abort(), times=1)
            await create.click()
            await pw.expect(dialog.get_by_role("alert")).to_contain_text("Нет связи с сервером")
            await pw.expect(dialog.get_by_label("Collection name")).to_have_value("Lantern Coast")
            if artifacts:
                await page.screenshot(path=Path(artifacts) / "retry.png")
            async with page.expect_response("**" + COLLECTIONS) as created:
                await create.click()
            response = await created.value
            assert response.status == 200 and response.request.method == "POST"
            collection_id = (await response.json())["collection_id"]
            assert type(collection_id) is int and collection_id != foreign_id
            selected = page.get_by_text(f"Lantern Coast (#{collection_id})", exact=True)
            await pw.expect(dialog).to_have_count(0)
            await pw.expect(selected).to_be_visible()
            await custom.click()
            select = dialog.get_by_role("button", name=f"Select Lantern Coast #{collection_id}")
            await pw.expect(select).to_be_visible()
            await pw.expect(dialog).not_to_contain_text("Private archive")
            if artifacts:
                await page.screenshot(path=Path(artifacts) / "library.png")
            await dialog.get_by_role("button", name="Cancel").click()
            await pw.expect(selected).to_be_visible()
            await page.get_by_role("button", name="Clear", exact=True).click()
            await custom.click()
            await select.click()
            await pw.expect(page.get_by_text("Step 11 of 14")).to_be_visible()
            await pw.expect(selected).to_be_visible()
            await next_step.click()
            await pw.expect(description).to_have_value(draft)
            await next_step.click()
            await pw.expect(selected).to_be_visible()
            if artifacts:
                await page.screenshot(path=Path(artifacts) / "review.png", full_page=True)
            await next_step.click()
            await page.get_by_label("Название игры").fill("Beacon")
            async with page.expect_response("**" + START) as started:
                await page.get_by_role("button", name="Создать игру", exact=True).click()
            response = await started.value
            assert response.status == 200
            body = response.request.post_data_json
            assert body["lore_collection_id"] == collection_id and body["text_description"] == draft
            await pw.expect(page).to_have_url(FRONTEND + "/projects")
            project_id = (await response.json())["project_id"]
            async with ownership_db() as db:
                project = await db.get(Project, project_id)
                assert project.user_id == 1 and project.lore_collection_id == collection_id
            state = await graph.get_checkpoint_state("1", project_id)
            assert state["success"] and state["wizard_input"].lore_collection_id == collection_id
            denied = await api.post(START, headers=bearer_for(1), json={**body, "lore_collection_id": foreign_id})
            assert denied.status_code == 404
            play.assert_awaited_once()
            print(f"Chromium {browser.version} | /wizard | aborted POST showed error, retry created #{collection_id}")
            print("Cancel kept the selection | clear, select again, draft intact")
            print(f"POST {START} 200 | lore_collection_id={collection_id} in request, project and graph | /projects")
            print(f"Foreign #{foreign_id} hidden | POST {START} {denied.status_code}")
        finally:
            await browser.close()
