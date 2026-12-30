"""Opt-in S07. Built Studio, real ASGI gates and SQLite, scripted generation and renderer."""

import os
import re
import shutil
from pathlib import Path
from unittest.mock import Mock
from urllib.parse import urlsplit
from zipfile import ZipFile

import pytest

from backend.services import release_policy
from backend.services.generated_policy import ContentHoldError
from backend.services.web_build import web_entry
from tests.generation import test_ir3_module_rollback as rollback

host = rollback.host
FRONTEND = os.getenv("KOTODAMA_PROMPT_UI_URL", "").rstrip("/")
CHROMIUM = shutil.which("chromium")
HEADED = os.getenv("KOTODAMA_UI_HEADED") == "1"
pytestmark = pytest.mark.skipif(
    urlsplit(FRONTEND).hostname not in {"127.0.0.1", "localhost"} or not CHROMIUM,
    reason="Set KOTODAMA_PROMPT_UI_URL to local built Studio and install Chromium",
)


async def tab_to(page, target):
    await target.wait_for()
    for _ in range(35):
        if await target.evaluate("el => el === document.activeElement"):
            return
        await page.keyboard.press("Tab")
    pytest.fail(f"Keyboard could not reach {target}")


async def check_layout(page, width, name):
    assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert await page.locator("main [role=alert]").evaluate_all(
        "nodes => nodes.every(n => n.scrollWidth <= n.clientWidth && n.getBoundingClientRect().right <= innerWidth)"
    )
    if directory := os.getenv("KOTODAMA_PROMPT_ARTIFACTS"):
        await page.screenshot(path=Path(directory) / f"s07-{width}-{name}.png", full_page=True)


@pytest.mark.parametrize(("width", "height"), [(390, 844), (1280, 900)])
async def test_refusals_in_chromium(host, bearer_for, monkeypatch, width, height):
    pw = pytest.importorskip("playwright.async_api", reason="Install Playwright for the live browser test")
    api, pid, billing, _, requests, _ = host
    before = await billing.get_balance(1)
    gen = "/api/v1/generation"
    project = f"{gen}/{pid}"
    original = (await api.get(f"{gen}/status/{pid}")).json()["web_export"]
    posts, previews = [], []
    drop = True

    async def route_request(route):
        nonlocal drop
        request = route.request
        url = urlsplit(request.url)
        if not url.path.startswith(("/api/", "/games/")):
            if url.netloc == urlsplit(FRONTEND).netloc:
                return await route.continue_()
            return await route.abort()
        if request.method == "POST" and not url.path.endswith("/preview"):
            posts.append(url.path)
            if drop:
                drop = False
                return await route.abort()
        headers = await request.all_headers()
        if url.path.startswith("/api/") and "authorization" not in headers:
            return await route.fulfill(status=401)
        response = await api.request(
            request.method, url.path + ("?" + url.query if url.query else ""),
            headers={k: v for k, v in headers.items() if k in {"authorization", "content-type"}},
            content=request.post_data_buffer,
        )
        if url.path.endswith("/preview"):
            previews.append(response.json().get("web_export"))
        await route.fulfill(status=response.status_code, content_type=response.headers.get("content-type"),
                            body=response.content)

    async with pw.async_playwright() as runtime:
        args = ["--force-renderer-accessibility", "--disable-gpu"]
        if HEADED and os.getenv("WAYLAND_DISPLAY"):
            args.append("--ozone-platform=wayland")
        browser = await runtime.chromium.launch(
            executable_path=CHROMIUM, headless=not HEADED, args=args, slow_mo=45 if HEADED else 0,
        )
        try:
            page = await browser.new_page(viewport={"width": width, "height": height}, is_mobile=width < 600)
            await page.route("**/*", route_request)
            await page.goto(FRONTEND)
            session = "t => sessionStorage.setItem('kotodama.session', t)"
            await page.evaluate(session, bearer_for(1)["Authorization"][7:])
            await page.reload()
            main = page.get_by_role("main")
            alert = main.get_by_role("alert")
            field = page.get_by_label("Описание игры")
            submit = page.get_by_role("button", name="Создать игру")
            await field.wait_for()
            if HEADED:
                await page.wait_for_timeout(1600)  # Allow the reader to establish its initial browse position.
            await tab_to(page, main.locator("summary"))
            await page.keyboard.press("Enter")
            await pw.expect(main.get_by_text("Можно использовать оружие", exact=False)).to_be_visible()
            await check_layout(page, width, "rules")
            await page.keyboard.press("Enter")
            await tab_to(page, field)
            await page.keyboard.insert_text("???")
            await page.keyboard.press("Tab")
            await pw.expect(submit).to_be_focused()
            await page.keyboard.press("Enter")
            await pw.expect(alert).to_contain_text("Нет связи")
            await pw.expect(alert).to_be_focused()
            await page.keyboard.press("Tab")
            await page.keyboard.press("Enter")
            await pw.expect(alert).to_contain_text("Смысл сцены неясен")
            await pw.expect(alert).to_be_focused()
            await pw.expect(alert).to_contain_text("не списан")
            await pw.expect(field).to_have_value("???")
            await check_layout(page, width, "review")
            if HEADED:
                await page.wait_for_timeout(1200)  # Let the external reader consume the event.
            await pw.expect(alert).to_be_focused()
            await page.keyboard.press("Shift+Tab")
            await pw.expect(field).to_be_focused()
            await page.keyboard.press("Control+a")
            await page.keyboard.insert_text("Бой с боссом")
            assert posts == [gen + "/start-prompt"] * 2 and await billing.get_balance(1) == before

            await page.goto(FRONTEND + "/wizard")
            next_step = page.get_by_role("button", name="Next", exact=True)
            for choice in ("Puzzle", "Top Down", "Pixel Art", "Fantasy", "Small Scale", "Keyboard Only",
                           None, None, None, None, None):
                if choice:
                    await tab_to(page, page.get_by_role("button", name=re.compile("^" + choice)))
                    await page.keyboard.press("Enter")
                await tab_to(page, next_step)
                await page.keyboard.press("Enter")
            draft = "Квест [adult]"
            description = page.get_by_label("Game Description")
            await pw.expect(description).to_be_focused()
            await page.keyboard.insert_text(draft)
            for _ in range(2):
                await tab_to(page, next_step)
                await page.keyboard.press("Enter")
            await tab_to(page, page.get_by_label("Название игры"))
            await page.keyboard.insert_text("Маяк")
            await page.keyboard.press("Enter")
            await pw.expect(alert).to_contain_text("18+")
            await pw.expect(alert).to_be_focused()
            await check_layout(page, width, "wizard")
            await page.keyboard.press("Tab")
            await page.keyboard.press("Enter")
            await pw.expect(description).to_have_value(draft)
            assert posts[2:] == [gen + "/start"] and await billing.get_balance(1) == before

            await page.goto(FRONTEND + "/projects")
            edit = page.get_by_label("Описание изменения")
            await tab_to(page, edit)
            await page.keyboard.insert_text(draft)
            await page.keyboard.press("Tab")
            await page.keyboard.press("Enter")
            await pw.expect(alert).to_contain_text("18+", timeout=15000)
            await pw.expect(edit).to_have_value(draft)
            await pw.expect(alert).to_be_focused()
            assert len(requests) == 1 and await billing.get_balance(1) == before
            await page.keyboard.press("Shift+Tab")
            await page.keyboard.press("Control+a")
            await page.keyboard.insert_text(rollback.BODY["text_description"])
            monkeypatch.setattr(release_policy, "_context", Mock(side_effect=ContentHoldError()))
            assert posts[3:] == [project + "/edit"]
            await page.keyboard.press("Tab")
            await page.keyboard.press("Enter")
            await pw.expect(alert).to_contain_text("Результат не прошёл", timeout=15000)
            await pw.expect(edit).to_have_value(rollback.BODY["text_description"])
            await pw.expect(main.locator("img")).to_have_count(0)
            await pw.expect(main).to_contain_text("предыдущая версия")
            await check_layout(page, width, "held")
            assert posts[3:] == [project + "/edit"] * 2
            assert len(requests) == 2 and await billing.get_balance(1) == before
            await tab_to(page, main.get_by_role("button", name="История запусков"))
            await page.keyboard.press("Enter")
            history = page.get_by_role("dialog")
            await tab_to(page, history.get_by_role("button", name=re.compile("Редактирование")))
            await page.keyboard.press("Enter")
            await pw.expect(history.get_by_role("alert")).to_contain_text("Результат не прошёл")
            await pw.expect(history).not_to_contain_text("STANDARD_ONLY")
            await page.keyboard.press("Escape")
            await tab_to(page, main.get_by_role("button", name="Скачать игру"))
            async with page.expect_download() as downloaded:
                await page.keyboard.press("Enter")
            entry = web_entry(pid, 1, original["job_id"])
            with ZipFile(await (await downloaded.value).path()) as bundle:
                assert bundle.read(entry.name) == entry.read_bytes()
                assert bundle.read(entry.with_suffix(".pck").name) == entry.with_suffix(".pck").read_bytes()
            await tab_to(page, main.get_by_role("link", name="Играть"))
            await page.keyboard.press("Enter")
            await main.locator("iframe").wait_for()
            assert previews[-1] == original

            await page.evaluate(session, bearer_for(2)["Authorization"][7:])
            await page.reload()
            await pw.expect(alert).to_contain_text("недоступен этому аккаунту")
            await pw.expect(main.locator("iframe")).to_have_count(0)
            await pw.expect(main.get_by_role("button", name="Скачать игру")).to_be_disabled()
            await check_layout(page, width, "denied")
            if HEADED:
                await page.wait_for_timeout(600)
            assert len(posts) == 5
            await page.goto(FRONTEND + "/profile")
            await pw.expect(main).to_contain_text("до запуска, баланс не меняется")
            await pw.expect(main).to_contain_text("Контент 18+ запрещён для всех")
            await page.goto(FRONTEND + "/lore")
            await tab_to(page, page.get_by_label("Collection name"))
            await page.keyboard.insert_text("Маяк")
            await page.keyboard.press("Tab")
            await page.keyboard.insert_text("???")
            await page.keyboard.press("Tab")
            await page.keyboard.press("Enter")
            await pw.expect(alert).to_be_focused()
            await pw.expect(alert).to_contain_text("Смысл сцены неясен")
            await pw.expect(page.get_by_label("Description (optional)")).to_have_value("???")
            assert posts[5:] == ["/api/v1/lore/collections"]
            await check_layout(page, width, "lore")
            print(f"Chromium {browser.version} {width}x{height}: keyboard, network retry, review, wizard, "
                  "edit denied then held, draft intact, history, prior ZIP and preview, "
                  "other owner denied, balance unchanged, profile and Lore")
        finally:
            await browser.close()
