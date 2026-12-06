"""Exercise production billing transactions on disposable file-backed SQLite."""

import asyncio
import json
from pathlib import Path
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import IntegrityError

from backend.core.config import get_settings
from backend.db.billing import initialize_schema, utc
from backend.models.schemas import Plan, Purchase, Subscription, TokenLedger
from backend.services import billing_service
from backend.services.billing_service import BillingService


@pytest.fixture
def clock(monkeypatch):
    instant = [datetime(2028, 1, 31, 12, tzinfo=UTC)]
    monkeypatch.setattr(billing_service, "now_utc", lambda: instant[0])
    return instant


async def test_catalog_and_paid_months(ownership_db, clock):
    service = BillingService()
    assert await service.get_balance(1) == {"generation": 0, "edit": 0}
    assert not await service.consume(1, "generation", "no-sub", success=True)
    async with ownership_db() as db:
        assert set(await db.scalars(select(Plan.code))) == {"premium", "diamond"}
    with pytest.raises(ValueError):
        await service.change_plan(1, "free", "free")
    first = await service.change_plan(1, "premium", "first", external_id="order-1")
    assert (first.amount_cents, first.tokens_granted, first.status) == (2500, {"generation": 2, "edit": 4}, "completed")
    assert first.id == (await service.change_plan(1, "premium", "first", external_id="order-1")).id
    assert (await service.monthly_grant(1, clock[0])).id == first.id
    features = await service.get_plan_features("premium")
    assert features["can_download"] and not features["watermark"] and not features["source_code_export"]
    assert features["export_formats"] == ["web", "native"]
    sub = await service.get_user_subscription(1)
    assert sub.seats == 1 and utc(sub.period_end) == datetime(2028, 2, 29, 12, tzinfo=UTC)
    with pytest.raises(ValueError):
        await service.monthly_grant(1, utc(sub.period_end))
    clock[0] = utc(sub.period_end)
    second = await service.monthly_grant(1, clock[0])
    assert (await service.monthly_grant(1, clock[0])).id == second.id
    assert await service.get_balance(1) == {"generation": 4, "edit": 8}
    assert utc((await service.get_user_subscription(1)).period_end).day == 31


async def test_rollover_once_per_boundary(ownership_db, clock):
    service = BillingService()
    await service.change_plan(1, "premium", "subscribe")
    await service.purchase_addon(1, "generation_addon", "bulk", quantity=5)
    await service.consume(1, "edit", "edit-1", success=True)
    sub = await service.get_user_subscription(1)
    with pytest.raises(ValueError):
        await service.apply_rollover(1, utc(sub.period_end))
    clock[0] = utc(sub.period_end)
    await service.apply_rollover(1, clock[0])
    assert await service.get_balance(1) == {"generation": 4, "edit": 3}
    await service.monthly_grant(1, clock[0])
    await service.apply_rollover(1, clock[0])
    assert await service.get_balance(1) == {"generation": 6, "edit": 7}
    for _ in range(3):
        clock[0] = utc((await service.get_user_subscription(1)).period_end)
        await service.monthly_grant(1, clock[0])
    assert await service.get_balance(1) == {"generation": 6, "edit": 12}


async def test_addon_requires_current_subscription(ownership_db, clock):
    service = BillingService()
    with pytest.raises(ValueError, match="active subscription"):
        await service.purchase_addon(1, "edit_addon", "no-plan")
    await service.change_plan(1, "premium", "join")
    for kind, price in (("edit_addon", 300), ("generation_addon", 600)):
        buy = await service.purchase_addon(1, kind, kind, quantity=2)
        assert buy.amount_cents == price * 2 and buy.tokens_granted == {kind.removesuffix("_addon"): 2}
        assert buy.id == (await service.purchase_addon(1, kind, kind, quantity=2)).id
        with pytest.raises(ValueError):
            await service.purchase_addon(1, kind, kind, quantity=1)
    clock[0] = utc((await service.get_user_subscription(1)).period_end)
    assert await service.get_user_subscription(1) is None
    with pytest.raises(ValueError, match="active subscription"):
        await service.purchase_addon(1, "edit_addon", "expired")
    async with ownership_db.begin() as db:
        sub = await db.scalar(select(Subscription))
        sub.status = "cancelled"
        sub.period_end = clock[0] + timedelta(days=1)
    with pytest.raises(ValueError, match="active subscription"):
        await service.purchase_addon(1, "edit_addon", "cancelled")
    assert await service.get_balance(1) == {"generation": 4, "edit": 6}
    async with ownership_db() as db:
        assert await db.scalar(select(func.count()).select_from(Purchase)) == 3


async def test_consumption_refund_and_concurrent_last_token(ownership_db):
    service = BillingService()
    await service.change_plan(1, "premium", "subscribe")
    assert not await service.consume(1, "generation", "build", success=False)
    assert not await service.refund_on_failed_playtest(1, "build")
    results = await asyncio.gather(*(service.consume(1, "generation", "build", success=True) for _ in range(4)))
    assert all(results) and await service.get_balance(1) == {"generation": 1, "edit": 4}
    with pytest.raises(ValueError):
        await service.consume(1, "edit", "build", success=True)
    results = await asyncio.gather(*(service.consume(1, "generation", f"other-{i}", success=True) for i in range(5)))
    assert sum(results) == 1
    assert not await service.consume(1, "generation", "overdraft", success=True)
    assert not await service.refund_on_failed_playtest(2, "build")
    assert all(await asyncio.gather(*(service.refund_on_failed_playtest(1, "build") for _ in range(3))))
    assert await service.get_balance(1) == {"generation": 1, "edit": 4}
    async with ownership_db() as db:
        debit = await db.scalar(
            select(TokenLedger).where(TokenLedger.reason == "consume", TokenLedger.ref_id == "build")
        )
        refund = await db.scalar(select(TokenLedger).where(TokenLedger.reason == "refund"))
        assert refund.ref_id == str(debit.id) and refund.delta == -debit.delta


async def test_configurable_diamond_and_switch(ownership_db, clock, tmp_path):
    service = BillingService()
    first = await service.change_plan(1, "premium", "join")
    config = json.loads(get_settings().billing_plans_path.read_text())
    diamond = config["diamond"]
    assert (diamond["price_cents"], diamond["monthly_grants"], diamond["features"]["seats"]) == (
        20000,
        {"generation": 20, "edit": 40},
        3,
    )
    diamond.update(price_cents=19750, monthly_grants={"generation": 11, "edit": 17}, rollover_cap=0)
    diamond["features"]["seats"] = 5
    diamond["addon_prices"]["edit_addon"] = 145
    path = tmp_path / "plans.json"
    path.write_text(json.dumps(config))
    async with ownership_db.kw["bind"].begin() as conn:
        await conn.run_sync(initialize_schema, path)
    clock[0] += timedelta(days=1)
    sub_id = (await service.get_user_subscription(1)).id
    paid = await service.change_plan(1, "diamond", "switch")
    assert paid.amount_cents == 19750 and first.amount_cents == 2500
    assert await service.get_balance(1) == {"generation": 11, "edit": 17}
    sub = await service.get_user_subscription(1)
    assert sub.id == sub_id and sub.seats == 5
    features = await service.get_plan_features("diamond")
    assert all(
        features[key]
        for key in (
            "source_code_export",
            "priority_queue",
            "white_label",
            "api_access",
            "commercial_license",
            "can_download",
            "addons_allowed",
        )
    )
    assert not features["watermark"]
    assert (await service.purchase_addon(1, "edit_addon", "extra")).amount_cents == 145


async def test_generation_settles_only_success_and_reverses_failed_playtest(ownership_db, monkeypatch):
    from unittest.mock import AsyncMock, Mock

    from fastapi import BackgroundTasks

    from backend.api import generation
    from backend.models.schemas import User
    from backend.schemas.agent_schemas import PlaytestReport, WizardInput

    service = BillingService()
    settings = service.settings.model_copy(update={"billing_enabled": True})
    service.settings = settings
    await service.change_plan(1, "premium", "first")
    progress = AsyncMock()
    monkeypatch.setattr(generation, "get_settings", lambda: settings)
    monkeypatch.setattr(generation, "get_billing_service", lambda: service)
    monkeypatch.setattr(generation, "get_progress_service", lambda: progress)
    wizard = WizardInput(
        project_name="game",
        text_description="A puzzle",
        genre="puzzle",
        perspective="top_down",
        art_style="pixel",
        scale="small",
        setting="forest",
    )

    for outcome, expected in (("failed", 2), ("late-playtest", 2), ("success", 1)):

        async def run(*, project_id, user_id, wizard_input):
            if outcome == "late-playtest":
                # A failed playtest arrives after an earlier success for this project.
                assert await service.consume(user_id, "generation", project_id, project_id=project_id, success=True)
            passed = outcome == "success"
            return {
                "success": passed,
                "attempt_number": 2,
                "playtest_report": PlaytestReport(success=passed, stability_score=100 if passed else 0),
            }

        monkeypatch.setattr(generation, "get_orchestrator", lambda: Mock(run_generation=run))
        tasks = BackgroundTasks()
        async with ownership_db() as db:
            await generation.start_generation(wizard, tasks, await db.get(User, 1), db)
        await tasks()
        assert (await service.get_balance(1))["generation"] == expected
        progress.finalize.assert_not_awaited()


async def test_payment_conflict_rolls_back_period_and_ledger(ownership_db, clock):
    service = BillingService()
    await service.change_plan(1, "premium", "first", external_id="confirmed-1")
    await service.purchase_addon(1, "generation_addon", "bulk", quantity=5)
    before = await service.get_balance(1)
    sub = await service.get_user_subscription(1)
    clock[0] = utc(sub.period_end)
    with pytest.raises(IntegrityError):
        await service.monthly_grant(1, clock[0], external_id="confirmed-1")
    assert await service.get_balance(1) == before
    async with ownership_db() as db:
        assert utc((await db.get(Subscription, sub.id)).period_end) == clock[0]
        assert not await db.scalar(select(TokenLedger.id).where(TokenLedger.reason == "rollover"))
    await service.monthly_grant(1, clock[0], external_id="confirmed-2")
    assert await service.get_balance(1) == {"generation": 6, "edit": 8}


async def test_late_playtest_refund_before_renewal(ownership_db, clock):
    service = BillingService()
    await service.change_plan(1, "premium", "first")
    await service.purchase_addon(1, "generation_addon", "bulk", quantity=5)
    await service.consume(1, "generation", "build", success=True)
    clock[0] = utc((await service.get_user_subscription(1)).period_end)
    await service.apply_rollover(1, clock[0])
    await service.refund_on_failed_playtest(1, "build")
    await service.monthly_grant(1, clock[0])
    assert await service.get_balance(1) == {"generation": 6, "edit": 8}


async def test_upgrade_phase19_table_twice(ownership_db):
    engine = ownership_db.kw["bind"]
    async with engine.begin() as conn:
        await conn.execute(text("DROP TABLE subscriptions"))
        phase19 = Path(__file__).resolve().parents[1] / "docker/postgres/phase19-subscriptions.sql"
        await conn.exec_driver_sql(phase19.read_text())
        await conn.execute(
            text(
                """INSERT INTO subscriptions (id,user_id,plan_type,is_active,stripe_subscription_id)
            VALUES (1,1,'free',true,NULL),(2,2,'starter',true,NULL),(3,3,'pro',false,NULL),
                   (4,3,'studio',true,'legacy-studio'),(5,2,'pro',true,NULL)"""
            )
        )
        await conn.execute(text("UPDATE subscriptions SET credits_remaining = 73 WHERE id = 4"))
    for _ in range(2):
        async with engine.begin() as conn:
            await conn.run_sync(initialize_schema, get_settings().billing_plans_path)
    async with ownership_db() as db:
        rows = (await db.scalars(select(Subscription).order_by(Subscription.id))).all()
        assert [(r.plan_code, r.status) for r in rows] == [
            (None, "inactive"),
            ("premium", "inactive"),
            ("premium", "inactive"),
            ("diamond", "active"),
            ("premium", "active"),
        ]
        assert (
            await db.scalar(text("SELECT credits_remaining FROM legacy_subscription_terms WHERE subscription_id=4"))
            == 73
        )
        assert rows[3].stripe_subscription_id == "legacy-studio"
        assert await db.scalar(select(func.count()).select_from(Purchase)) == 0
    async with engine.begin() as conn:
        columns = await conn.run_sync(lambda c: {col["name"] for col in inspect(c).get_columns("subscriptions")})
        assert not columns.intersection({"credits_remaining", "credits_total", "plan_type"})
    service = BillingService()
    assert await service.get_balance(1) == {"generation": 0, "edit": 0}
    assert await service.get_balance(2) == {"generation": 2, "edit": 4}
    assert await service.get_balance(3) == {"generation": 20, "edit": 40}
