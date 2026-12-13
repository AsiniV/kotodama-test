"""Admin HTTP contracts with real bearer authentication and an isolated SQLite ledger."""
import asyncio
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from backend.api import generation
from backend.core.config import get_settings
from backend.db.billing import initialize_schema
from backend.main import app
from backend.models.schemas import CreditLedger, Project, ProjectTokenReservation
from backend.services.billing_service import BillingService

ADMIN = "/api/v1/admin"
CREDITS = ADMIN + "/users/1/credits/adjust"
SUB = ADMIN + "/users/1/subscription"


@pytest.fixture
async def api(ownership_db):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def test_every_admin_endpoint_checks_current_role(api, bearer_for):
    headers = bearer_for(1)
    routes = [
        ("GET", "/users"), ("PATCH", "/users/1"), ("GET", "/plans"), ("PUT", "/plans/premium"),
        ("GET", "/subscriptions"), ("POST", "/users/1/subscription"), ("DELETE", "/subscriptions/1"),
        ("POST", "/users/1/credits/adjust"), ("GET", "/generations"), ("GET", "/queue"),
        ("GET", f"/generations/{uuid4()}/status"),
        ("GET", f"/generations/{uuid4()}/runs"), ("GET", f"/generations/{uuid4()}/runs/{uuid4()}"),
    ]
    for method, path in routes:
        assert (await api.request(method, ADMIN + path)).status_code == 401, path
        assert (await api.request(method, ADMIN + path, headers=headers)).status_code == 403, path


async def test_role_changes_and_block_apply_to_existing_bearer(api, bearer_for):
    admin, alice = bearer_for(3), bearer_for(1)
    users = ADMIN + "/users"
    target = users + "/1"
    assert (await api.patch(target, headers=admin, json={"is_superuser": True})).json()["is_superuser"] is True
    listed = (await api.get(users + "?limit=1&offset=1", headers=alice)).json()
    assert listed == [dict(id=2, email="bob@example.org", username="bob", is_active=True, is_superuser=False)]
    assert (await api.patch(target, headers=admin, json={"is_active": False})).json()["is_active"] is False
    for path in (users, "/api/v1/auth/me"):
        assert (await api.get(path, headers=alice)).status_code == 401
    assert (await api.patch(target, headers=admin, json={"is_active": True})).json()["is_superuser"] is True
    assert (await api.patch(target, headers=admin, json={"is_superuser": False})).status_code == 200
    assert (await api.get(users, headers=alice)).status_code == 403
    assert (await api.get("/api/v1/auth/me", headers=alice)).status_code == 200
    assert (await api.patch(target, headers=admin, json={"hashed_password": "x"})).status_code == 422
    assert (await api.patch(users + "/999", headers=admin, json={"is_active": False})).status_code == 404


async def test_signed_credit_adjustments_use_one_audited_ledger(api, bearer_for, ownership_db):
    admin = bearer_for(3)
    credit = {"token_type": "edit", "delta": 4, "idempotency_key": "support-ticket"}
    first, replay = await asyncio.gather(*(api.post(CREDITS, headers=admin, json=credit) for _ in range(2)))
    assert first.status_code == replay.status_code == 200
    assert first.json() == replay.json()
    assert (await api.post(CREDITS, headers=admin, json=credit | {"delta": 1})).status_code == 409
    debit = credit | {"delta": -2, "idempotency_key": "correction"}
    assert (await api.post(CREDITS, headers=admin, json=debit)).status_code == 200
    assert (await api.post(CREDITS, headers=admin, json=credit | {"delta": 0})).status_code == 422
    async with ownership_db() as db:
        rows = (await db.scalars(select(CreditLedger).order_by(CreditLedger.id))).all()
        assert [(r.user_id, r.delta, r.token_type, r.reason, r.ref_id) for r in rows] == [
            (1, 4, "edit", "admin_adjust", "admin:3"), (1, -2, "edit", "admin_adjust", "admin:3"),
        ]
        assert rows[0].id == first.json()["ledger_id"]
    assert await BillingService().get_balance(1) == {"generation": 0, "edit": 2}


async def test_adjustment_preserves_reserved_tokens(api, bearer_for, ownership_db):
    billing = BillingService()
    await billing.change_plan(1, "premium", "start")
    project = str(uuid4())
    async with ownership_db.begin() as db:
        db.add(Project(id=project, name="Reserved", user_id=1))
        await db.flush()
        db.add(ProjectTokenReservation(project_id=project, user_id=1, token_type="generation", operation_id=project))
    debit = {"token_type": "generation", "delta": -2, "idempotency_key": "remove"}
    admin = bearer_for(3)
    assert (await api.post(CREDITS, headers=admin, json=debit)).status_code == 409
    assert (await api.post(CREDITS, headers=admin, json=debit | {"delta": -1})).status_code == 200
    assert (await billing.get_balance(1))["generation"] == 1


async def test_catalog_and_subscription_changes_reach_billing(api, bearer_for, ownership_db):
    admin = bearer_for(3)
    terms = (await api.get(ADMIN + "/plans", headers=admin)).json()
    assert [row["code"] for row in terms] == ["premium", "diamond"]
    diamond = terms[1]
    code = diamond.pop("code")
    diamond["monthly_grants"]["edit"] = 48
    invalid = await api.put(ADMIN + "/plans/" + code, headers=admin, json=diamond | {"price_cents": 2**31})
    assert invalid.status_code == 422
    assert (await api.put(ADMIN + "/plans/" + code, headers=admin, json=diamond)).status_code == 200
    async with ownership_db.kw["bind"].begin() as conn:
        await conn.run_sync(initialize_schema, get_settings().billing_plans_path)
    for plan in ("premium", "diamond"):
        request = {"plan_code": plan, "idempotency_key": plan}
        purchase = await api.post(SUB, headers=admin, json=request)
        assert purchase.status_code == 200
        assert (await api.post(SUB, headers=admin, json=request)).json() == purchase.json()
    billing = BillingService()
    sub = await billing.get_user_subscription(1)
    assert sub.plan_code == "diamond" and sub.seats == 3
    assert (await billing.get_balance(1))["edit"] == 4 + 48
    path = ADMIN + "/subscriptions"
    listed = (await api.get(path, headers=admin)).json()
    assert [(s["id"], s["user_id"], s["plan_code"], s["status"]) for s in listed] == [(sub.id, 1, code, "active")]
    assert (await api.delete(f"{path}/{sub.id}", headers=admin)).status_code == 204
    assert await billing.get_user_subscription(1) is None
    assert (await api.get(path, headers=admin)).json()[0]["status"] == "inactive"


async def test_generation_queue_and_status_across_accounts(api, bearer_for, ownership_db, monkeypatch):
    running, done = str(uuid4()), str(uuid4())
    async with ownership_db.begin() as db:
        db.add_all([Project(id=running, name="Editing", status="ready", user_id=1),
                    Project(id=done, name="Finished", status="ready", user_id=2)])
        await db.flush()
        db.add(ProjectTokenReservation(project_id=running, user_id=1, token_type="edit", operation_id=str(uuid4())))
    lookup = AsyncMock(return_value=dict(status="running", progress=42, current_stage="coder",
                                         attempt_number=2, logs=["building"]))
    monkeypatch.setattr(generation, "get_orchestrator", lambda: Mock(get_status=lookup))
    admin = bearer_for(3)
    rows = (await api.get(ADMIN + "/generations", headers=admin)).json()
    assert {(r["project_id"], r["user_id"]) for r in rows} == {(running, 1), (done, 2)}
    queue = (await api.get(ADMIN + "/queue", headers=admin)).json()
    assert [(r["project_id"], r["token_type"]) for r in queue] == [(running, "edit")]
    status = (await api.get(f"{ADMIN}/generations/{running}/status", headers=admin)).json()
    assert (status["project_id"], status["status"], status["progress"], status["attempt_number"]) == (running, "running", 42, 2)
    lookup.assert_awaited_once_with(running)


async def test_phase23_ledger_upgrade_keeps_postings_and_constraints(ownership_db):
    engine = ownership_db.kw["bind"]
    async with engine.begin() as conn:
        await conn.exec_driver_sql("ALTER TABLE plans DROP COLUMN admin_managed")
        await conn.exec_driver_sql("DROP TABLE token_ledger")
        await conn.exec_driver_sql("""CREATE TABLE token_ledger (
            id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
            project_id CHAR(32) REFERENCES projects(id) ON DELETE SET NULL, token_type VARCHAR(16) NOT NULL,
            delta INTEGER NOT NULL, reason VARCHAR(16) NOT NULL, ref_id VARCHAR NOT NULL,
            idempotency_key VARCHAR UNIQUE NOT NULL, created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            CHECK (token_type IN ('generation','edit')),
            CHECK ((reason IN ('grant','addon','refund') AND delta > 0) OR
                   (reason IN ('rollover','consume') AND delta < 0)))""")
        await conn.exec_driver_sql("""INSERT INTO token_ledger (id, user_id, token_type, delta, reason, ref_id, idempotency_key)
                                      VALUES (15, 1, 'edit', 3, 'grant', 'old', 'old')""")
    billing = BillingService()
    for _ in range(2):
        async with engine.begin() as conn:
            await conn.run_sync(initialize_schema, get_settings().billing_plans_path)
        row = await billing.adjust_credits(1, "edit", -1, 3, "new")
        assert row.id > 15
    async with ownership_db() as db:
        assert (await db.get(CreditLedger, 15)).idempotency_key == "old"
    assert (await billing.get_balance(1))["edit"] == 2
    with pytest.raises(IntegrityError):
        async with ownership_db.begin() as db:
            db.add(CreditLedger(user_id=1, token_type="edit", delta=-1, reason="grant", ref_id="x", idempotency_key="x"))
