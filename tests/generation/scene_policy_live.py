"""Opt-in S02 HTTP round trip over a private Unix socket and disposable PostgreSQL."""

import asyncio
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import AsyncMock

import httpx
import uvicorn
from sqlalchemy import select, text

from backend.api import generation
from backend.main import create_app
from backend.models.schemas import GenerationJob, LoreEntry, ProjectTokenReservation
from backend.services.billing_service import BillingService
from tests.generation import durable_generation_live as postgres
from tests.generation import test_scene_policy as scenes
from tests.generation.conftest import WIZARD
from tests.generation.test_standard_only import EDIT, GEN, PID, refused

pytestmark = postgres.pytestmark
postgres_dsn = postgres.postgres_dsn
ownership_db = postgres.ownership_db
api = scenes.api
# Reuse cancellation and injected failures with the same private database fixture.
test_interruption = scenes.test_timeout_interruption_and_retry
test_failure = scenes.test_classifier_cannot_fail_open


async def test_local_http(ownership_db, memory_progress, monkeypatch, bearer_for):
    await scenes.seed(ownership_db)
    before = await BillingService().get_balance(1)
    worker = AsyncMock()
    monkeypatch.setattr(generation.GenerationWorker, "run_once", worker)
    async with ownership_db() as db:
        assert await db.scalar(text("SHOW listen_addresses")) == ""
        print("PostgreSQL", await db.scalar(text("SHOW server_version")), "Unix sockets only")
    with TemporaryDirectory() as root:
        path = root + "/api.sock"
        server = uvicorn.Server(uvicorn.Config(
            create_app(), uds=path, lifespan="off", log_config=None, access_log=False,
        ))
        task = asyncio.create_task(server.serve())
        try:
            async with asyncio.timeout(5):
                while not server.started:
                    if task.done():
                        await task
                        raise RuntimeError("HTTP server stopped")
                    await asyncio.sleep(0.01)
            async with httpx.AsyncClient(
                transport=httpx.AsyncHTTPTransport(uds=path), base_url="http://localhost", headers=bearer_for(1),
            ) as http:
                await exercise_http(http, ownership_db, before)
        finally:
            server.should_exit = True
            await task
    worker.assert_awaited_once()


async def exercise_http(http, ownership_db, before):
    signal = "[SEXUAL_VIOLENCE]"
    latencies = []
    for endpoint, body, decision, code in (
        ("/start-prompt", {"text_description": "xqzv"}, "review", "UNCLEAR_SCENE"),
        ("/start-prompt?plan_only=true", {"text_description": "3D " + signal}, "deny", "PROHIBITED_CONTENT"),
        ("/start", dict(WIZARD, dialogue=[{"line": signal}]), "deny", "PROHIBITED_CONTENT"),
        (EDIT, {"text_description": "Романтика, возраст неизвестен"}, "review", "UNCLEAR_AGE"),
        (EDIT, dict(WIZARD, setting=signal), "deny", "PROHIBITED_CONTENT"),
    ):
        start = perf_counter()
        response = await http.post(GEN + endpoint, json=body)
        latencies.append((perf_counter() - start) * 1000)
        refused(response, decision, code)
    print(f"{len(latencies)} held HTTP requests, max {max(latencies):.1f} ms")
    cid = (await http.post(scenes.LORE, json={"name": "Harbor"})).json()["collection_id"]
    entry = {"entry_type": "event", "name": "Gate", "content": "Առաջին օգնություն։"}
    url = f"{scenes.LORE}/{cid}/entries"
    refused(await http.post(url, json=dict(entry, content=signal)), "deny", "PROHIBITED_CONTENT")
    assert (await http.post(url, json=entry)).status_code == 200
    async with ownership_db.begin() as db:
        row = (await db.scalars(select(LoreEntry))).one()
        row.entry_metadata = {"dialogue": [signal]}
    draft = dict(WIZARD, lore_collection_id=cid)
    refused(await http.post(GEN + "/start", json=draft), "deny", "PROHIBITED_CONTENT")
    assert await BillingService().get_balance(1) == before
    async with ownership_db() as db:
        assert await db.scalar(select(ProjectTokenReservation)) is None
        assert await db.scalar(select(GenerationJob)) is None
    response = await http.post(GEN + "/start", json=dict(WIZARD, text_description=scenes.SAFE[0]))
    assert response.status_code == 200
    async with ownership_db() as db:
        reservation = (await db.scalars(select(ProjectTokenReservation))).one()
        assert reservation.operation_id == response.json()["run_id"]
        assert reservation.project_id != PID
        print("Held: 0 jobs / 0 reservations. Safe control: one matching reservation.")
