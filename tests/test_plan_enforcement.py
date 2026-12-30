"""Mounted phase 22 routes, real JWTs and ledger, local artifacts and a stub worker."""
import asyncio
from io import BytesIO
from unittest.mock import AsyncMock, Mock
from zipfile import ZipFile

import httpx
import pytest
from sqlalchemy import func, select

from backend.api import generation
from backend.core import paths
from backend.core.config import get_settings
from backend.main import app
from backend.models.schemas import Project, Purchase, Subscription, TokenLedger
from backend.schemas.agent_schemas import PlaytestReport
from backend.services.billing_service import BillingService

GEN = "/api/v1/generation"
ADDONS = "/api/v1/billing/addons"
WIZARD = dict(project_name="Lantern", text_description="A puzzle", genre="puzzle",
              perspective="top_down", art_style="pixel", scale="small", setting="forest", user_id=2)


def outcome(passed):
    return {"success": passed, "playtest_report": PlaytestReport(success=passed, stability_score=90 if passed else 0)}


@pytest.fixture
async def api(ownership_db, bearer_for, memory_progress, monkeypatch, tmp_path):
    monkeypatch.setenv("BILLING_ENABLED", "false")
    monkeypatch.setenv("WORKSPACE_ROOT", str(tmp_path))
    get_settings.cache_clear()
    run = AsyncMock(return_value=outcome(True))
    monkeypatch.setattr(generation, "get_orchestrator", lambda: Mock(run_generation=run))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                 headers=bearer_for(1)) as http:
        yield http, run


async def cancel_plan(db_factory):
    async with db_factory.begin() as db:
        sub = await db.scalar(select(Subscription).where(Subscription.user_id == 1))
        sub.status = "cancelled"


async def test_generation_requires_active_subscription_before_creating_project(api, ownership_db):
    http, run = api
    billing = BillingService()
    await billing.change_plan(2, "diamond", "other")
    for prior_subscription in (False, True):
        if prior_subscription:
            await billing.change_plan(1, "premium", "signup")
            await cancel_plan(ownership_db)
        denied = await http.post(GEN + "/start", json=WIZARD)
        assert denied.status_code == 402 and denied.json()["detail"]["code"] == "SUBSCRIPTION_REQUIRED"
    run.assert_not_called()
    async with ownership_db() as db:
        assert await db.scalar(select(func.count()).select_from(Project)) == 0


async def test_generation_charges_after_playtest_and_offers_addon_when_empty(api):
    http, run = api
    billing = BillingService()
    await billing.change_plan(1, "premium", "signup")
    for balance in (2, 1):
        async def generate(*, project_id, user_id, wizard_input):
            assert user_id == "1" and project_id == wizard_input.project_name
            assert (await billing.get_balance(1))["generation"] == balance
            return outcome(True)
        run.side_effect = generate
        started = await http.post(GEN + "/start", json=WIZARD)
        assert started.status_code == 200 and started.json()["estimated_credits"] == 1
        assert await billing.get_balance(1) == {"generation": balance - 1, "edit": 4}
    denied = await http.post(GEN + "/start", json=WIZARD)
    assert denied.status_code == 402
    detail = denied.json()["detail"]
    assert detail["code"] == "NO_GENERATION_TOKEN" and detail["addon"]["price_cents"] == 600
    assert "$6" in detail["message"] and run.await_count == 2


@pytest.mark.parametrize("failure", ["failed-playtest", "late-failed-playtest", "missing-report", "worker-error"])
async def test_failure_leaves_token_available(api, ownership_db, failure):
    http, run = api
    billing = BillingService()
    await billing.change_plan(1, "premium", "signup")
    async def fail(*, project_id, user_id, wizard_input):
        if failure == "late-failed-playtest":
            assert await billing.consume(user_id, "generation", project_id, project_id=project_id, success=True)
        if failure == "worker-error":
            raise RuntimeError("offline worker failed")
        if failure == "missing-report":
            return {"success": True}
        return outcome(False)
    run.side_effect = fail
    started = await http.post(GEN + "/start", json=WIZARD)
    assert started.status_code == 200
    assert await billing.get_balance(1) == {"generation": 2, "edit": 4}
    denied = await http.post(f"{GEN}/{started.json()['project_id']}/edit", json=WIZARD)
    assert denied.status_code == 409
    async with ownership_db() as db:
        rows = (await db.execute(select(TokenLedger.reason, TokenLedger.delta)
                                 .where(TokenLedger.project_id == started.json()["project_id"])
                                 .order_by(TokenLedger.id))).all()
        assert rows == ([("consume", -1), ("refund", 1)] if failure == "late-failed-playtest" else [])
    run.side_effect = None
    assert (await http.post(GEN + "/start", json=WIZARD)).status_code == 200
    assert (await billing.get_balance(1))["generation"] == 1


async def test_two_generations_cannot_start_on_the_same_last_token(api):
    http, run = api
    billing = BillingService()
    await billing.change_plan(1, "premium", "signup")
    await billing.consume(1, "generation", "previous", success=True)
    running, finish = asyncio.Event(), asyncio.Event()
    async def generate(**kwargs):
        running.set()
        await asyncio.wait_for(finish.wait(), 10)
        return outcome(True)
    run.side_effect = generate
    first = asyncio.create_task(http.post(GEN + "/start", json=WIZARD))
    try:
        await asyncio.wait_for(running.wait(), 10)
        second = await http.post(GEN + "/start", json=WIZARD)
        assert second.status_code == 402 and second.json()["detail"]["code"] == "NO_GENERATION_TOKEN"
        assert (await billing.get_balance(1))["generation"] == 1
    finally:
        finish.set()
        assert (await first).status_code == 200
    assert (await billing.get_balance(1))["generation"] == 0 and run.await_count == 1


async def test_edit_charges_only_its_own_token_on_success(api, ownership_db, bearer_for):
    http, run = api
    billing = BillingService()
    await billing.change_plan(1, "premium", "signup")
    pid = (await http.post(GEN + "/start", json=WIZARD)).json()["project_id"]
    url = f"{GEN}/{pid}/edit"
    assert (await http.post(url, json=WIZARD, headers=bearer_for(2))).status_code == 404
    await cancel_plan(ownership_db)  # Existing edit tokens are sufficient.
    run.return_value = outcome(False)
    assert (await http.post(url, json=WIZARD)).status_code == 200
    assert await billing.get_balance(1) == {"generation": 1, "edit": 4}
    run.return_value = outcome(True)
    for remaining in (3, 2, 1, 0):
        response = await http.post(url, json=WIZARD)
        assert response.status_code == 200 and response.json()["project_id"] == pid
        assert await billing.get_balance(1) == {"generation": 1, "edit": remaining}
    denied = await http.post(url, json=WIZARD)
    detail = denied.json()["detail"]
    assert denied.status_code == 402 and detail["code"] == "NO_EDIT_TOKEN"
    assert detail["addon"]["price_cents"] == 300 and "$3" in detail["message"]
    assert run.await_count == 6


async def test_addon_requires_active_bearer_and_confirmed_payment(api, ownership_db):
    http, _ = api
    billing = BillingService()
    await billing.change_plan(2, "diamond", "other")
    body = {"kind": "generation_addon", "idempotency_key": "order", "user_id": 2}
    assert (await http.post(ADDONS, json=body)).status_code == 403
    await billing.change_plan(1, "premium", "signup")
    result = await http.post(ADDONS, json=body)
    assert result.status_code == 202
    order = result.json()
    assert order["amount_cents"] == 600 and order["status"] == "pending"
    assert (await http.post(ADDONS, json=body)).json() == order
    assert (await http.post(ADDONS, json={**body, "kind": "edit_addon"})).status_code == 409
    async with ownership_db() as db:
        assert (await db.get(Purchase, order["order_id"])).user_id == 1
    await cancel_plan(ownership_db)
    assert (await http.post(ADDONS, json=body)).status_code == 403
    assert await billing.get_balance(1) == {"generation": 2, "edit": 4}


async def test_built_game_included_and_sources_check_owner_then_feature(api, ownership_db, bearer_for):
    http, run = api
    billing = BillingService()
    await billing.change_plan(1, "premium", "signup")

    async def generate(project_id, **kwargs):
        game = paths.godot_project_path(project_id)
        game.mkdir(parents=True)
        (game / "project.godot").write_bytes(b"source")
        from tests.conftest import fixture_review
        fixture_review(game)
        return outcome(True)

    run.side_effect = generate
    pid = (await http.post(GEN + "/start", json=WIZARD)).json()["project_id"]
    bundle, = paths.project_exports(pid, 1).iterdir()
    (bundle / "private.gd").write_bytes(b"source")
    url = f"{GEN}/{pid}/download"
    for meta in (False, True):
        denied = await http.get(url, params={"format": "source", "meta": meta})
        assert denied.status_code == 403
        for other in (2, 3):
            assert (await http.get(url, params={"format": "source", "meta": meta}, headers=bearer_for(other))).status_code == 404
            assert (await http.get(url, headers=bearer_for(other))).status_code == 404
    for active in (True, False):
        if not active:
            await cancel_plan(ownership_db)
        response = await http.get(url)
        assert response.status_code == 200
        with ZipFile(BytesIO(response.content)) as archive:
            assert sorted(archive.namelist()) == [f"{pid}_web.{ext}" for ext in ("html", "js", "pck", "wasm")]
            assert archive.read(f"{pid}_web.pck") == b"GDPC"
    assert await billing.get_balance(1) == {"generation": 1, "edit": 4}
    await billing.change_plan(1, "diamond", "upgrade")
    source = await http.get(url, params={"format": "source"})
    assert source.status_code == 200
    with ZipFile(BytesIO(source.content)) as archive:
        assert archive.read("project.godot") == b"source"
