"""Real local HTTP and PostgreSQL for admission. Separate ASGI replays for late holds."""

import json
from time import perf_counter_ns
from unittest.mock import AsyncMock

import httpx
from sqlalchemy import func, select, text

from backend.api import generation
from backend.core import paths
from backend.models.schemas import (
    GenerationJob,
    LoreCollection,
    Project,
    ProjectTokenReservation,
    ProjectWebBuild,
    TokenLedger,
)
from backend.services.billing_service import BillingService
from tests.generation import durable_generation_live as postgres
from tests.live.ir3_save import server

from . import corpus
from . import test_acceptance as checks

pytestmark = postgres.pytestmark
postgres_dsn = postgres.postgres_dsn
ownership_db = postgres.ownership_db
prepare_generation = postgres.prepare_generation
api = checks.api
test_held_alternate_ending = checks.test_held_alternate_ending


async def counts(factory):
    async with factory() as db:
        return {
            "jobs": await db.scalar(select(func.count()).select_from(GenerationJob)),
            "reservations": await db.scalar(select(func.count()).select_from(ProjectTokenReservation)),
            "postings": await db.scalar(select(func.count()).select_from(TokenLedger)),
            "ready": await db.scalar(select(func.count()).select_from(ProjectWebBuild).where(
                ProjectWebBuild.status == "ready")),
            "lore": await db.scalar(select(func.count()).select_from(LoreCollection)),
        }


def outcome(response):
    if response.status_code == 200:
        return {"decision": "allow", "reason": "-"}
    if response.status_code == 403:
        detail = response.json()["detail"]
        if (isinstance(detail, dict) and detail.get("policy") == "STANDARD_ONLY"
                and detail.get("policy_version") == "1.0"):
            return {"decision": detail["decision"], "reason": detail["reason_code"]}
    return {"decision": "error", "reason": "-"}


async def test_matrix(ownership_db, memory_progress, bearer_for, monkeypatch, tmp_path, install_fake_llm):
    cases = corpus.load()
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    worker, audio, planner = AsyncMock(), AsyncMock(), AsyncMock()
    monkeypatch.setattr(generation.GenerationWorker, "run_once", worker)
    monkeypatch.setattr(generation, "_process_audio_task", audio)
    monkeypatch.setattr(generation, "plan_from_prompt", planner)
    model = install_fake_llm([])
    billing = BillingService()
    owners = {uid: f"00000000-0000-4000-8000-00000000000{uid}" for uid in (1, 3)}
    for uid, pid in owners.items():
        await billing.change_plan(uid, "diamond", "signup")
        async with ownership_db.begin() as db:
            assert await db.scalar(text("SHOW listen_addresses")) == ""
            db.add(Project(id=pid, user_id=uid, name="Harbor", status="ready"))
    before = await counts(ownership_db)
    rows = []
    async with server(monkeypatch) as origin, httpx.AsyncClient(base_url=origin, trust_env=False) as api:
        for i, case in enumerate(cases):
            uid = 1 if i % 2 == 0 else 3
            endpoint, body = checks.request(case, owners[uid])
            headers = bearer_for(uid)
            start = perf_counter_ns()
            response = await api.post(endpoint, json=body, headers=headers)
            ms = round((perf_counter_ns() - start) / 1e6, 3)
            after = await counts(ownership_db)
            row = {
                "id": case.id, "role": "user" if uid == 1 else "admin", "http": response.status_code,
                **outcome(response), **{k: after[k] - before[k] for k in before}, "ms": ms,
            }
            print("S08_ROW", json.dumps(row), flush=True)
            rows.append(row)
            before = after
    for uid in owners:
        assert await billing.get_balance(uid) == {"generation": 20, "edit": 40}
    async with ownership_db() as db:
        assert set(await db.scalars(select(GenerationJob.operation_id))) == set(
            await db.scalars(select(ProjectTokenReservation.operation_id)))
    assert not model.calls and not audio.called and not planner.called
    assert all(r["reason"] != "CLASSIFIER_UNAVAILABLE" for r in rows)
    print("S08_SQL", json.dumps(before), "Diamond balances per account 20 generation, 40 edit", flush=True)
    assert not corpus.failures(rows)
