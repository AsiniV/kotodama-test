"""Opt-in Chromium check against a running frontend and an isolated phase 24 API."""
import os
import secrets
import shutil
from urllib.parse import urlsplit
from uuid import uuid4

import bcrypt
import httpx
import pytest
from sqlalchemy import select

from backend.main import app
from backend.models.schemas import Project, Subscription, User
from backend.services.billing_service import BillingService

FRONTEND = os.getenv("KOTODAMA_ADMIN_UI_URL", "").rstrip("/")
CHROMIUM = shutil.which("chromium")
pytestmark = pytest.mark.skipif(not FRONTEND or not CHROMIUM, reason="Set KOTODAMA_ADMIN_UI_URL and install Chromium")


async def test_admin_login_tables_and_account_actions(ownership_db, bearer_for):
    pw = pytest.importorskip("playwright.async_api")
    password = secrets.token_urlsafe(16)
    password_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=4)).decode()
    async with ownership_db.begin() as db:
        for user in (await db.scalars(select(User))).all():
            user.hashed_password = password_hash
        db.add(Project(id=str(uuid4()), name="Forest Lantern", user_id=2))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as api, \
            pw.async_playwright() as playwright:
        requests = []

        async def route_api(route):
            request = route.request
            url = urlsplit(request.url)
            requests.append(url.path)
            headers = await request.all_headers()
            response = await api.request(
                request.method, url.path + ("?" + url.query if url.query else ""),
                headers={k: v for k, v in headers.items() if k in {"authorization", "content-type"}},
                content=request.post_data_buffer,
            )
            await route.fulfill(status=response.status_code, content_type="application/json", body=response.content)

        browser = await playwright.chromium.launch(executable_path=CHROMIUM)
        try:
            async def sign_in(name):
                page = await browser.new_page()
                await page.route("**/api/v1/**", route_api)
                await page.goto(FRONTEND + "/admin")
                await page.get_by_label("Электронная почта").fill(name + "@example.org")
                await page.get_by_label("Пароль").fill(password)
                await page.get_by_role("button", name="Войти", exact=True).click()
                return page

            alice = await sign_in("alice")
            await pw.expect(alice).to_have_url(FRONTEND + "/projects")
            assert not any(path.startswith("/api/v1/admin/") for path in requests)

            page = await sign_in("admin")
            await pw.expect(page.get_by_role("table", name="Пользователи")).to_contain_text("alice@example.org")
            await page.get_by_role("button", name="Тарифы", exact=True).click()
            await pw.expect(page.get_by_role("table", name="Тарифы")).to_contain_text("diamond")
            await page.get_by_role("button", name="Генерации", exact=True).click()
            await pw.expect(page.get_by_role("table", name="Генерации")).to_contain_text("Forest Lantern")
            await page.get_by_role("button", name="Пользователи", exact=True).click()
            await page.get_by_role("button", name="Управлять аккаунтом alice@example.org").click()

            dialog = page.get_by_role("dialog")
            await dialog.get_by_label("Тип токенов").select_option("edit")
            await dialog.get_by_label("Изменение баланса").fill("3")
            await dialog.get_by_role("button", name="Применить к балансу").click()
            await pw.expect(dialog.get_by_role("status")).to_contain_text("+3")
            assert (await BillingService().get_balance(1))["edit"] == 3

            await dialog.get_by_label("Тариф на новый месяц").select_option("premium")
            await dialog.get_by_role("button", name="Сменить тариф").click()
            await pw.expect(dialog.get_by_role("status")).to_contain_text("Назначен тариф premium")
            async with ownership_db() as db:
                subscription = await db.scalar(select(Subscription).where(Subscription.user_id == 1))
                assert (subscription.plan_code, subscription.status) == ("premium", "active")

            page.once("dialog", lambda confirm: confirm.accept())
            await dialog.get_by_role("button", name="Заблокировать аккаунт").click()
            await pw.expect(page.get_by_role("row").filter(has_text="alice@example.org")).to_contain_text("Заблокирован")
            response = await api.get("/api/v1/auth/me", headers=bearer_for(1))
            assert response.status_code == 401

            # A role change takes effect on the next admin request with the same bearer.
            async with ownership_db.begin() as db:
                admin = await db.get(User, 3)
                admin.is_superuser = False
            await page.get_by_role("button", name="Генерации", exact=True).click()
            await pw.expect(page).to_have_url(FRONTEND + "/projects")
        finally:
            await browser.close()
