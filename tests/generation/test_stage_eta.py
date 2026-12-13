"""Authenticated HTTP starts, real LangGraph and auto-export with controlled elapsed time."""
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select

from backend.api import generation
from backend.core.config import get_settings
from backend.main import app
from backend.models.schemas import GenerationTimingSample, Project
from backend.schemas.agent_schemas import PlaytestReport
from backend.services.billing_service import BillingService
from backend.services.export_service import get_export_service
from backend.services.orchestration import OrchestratorService
from backend.services.progress_service import ProgressService
from backend.services.workspace_manager import WorkspaceManager

GEN = "/api/v1/generation"
WIZARD = {
    "genre": "adventure", "perspective": "top_down", "art_style": "pixel_art", "setting": "fantasy",
    "scale": "small", "text_description": "Explore the forest trail", "project_name": "Forest trail",
}
PASS = PlaytestReport(success=True, stability_score=95)
FAIL = PlaytestReport(success=False, stability_score=10)
SECONDS = {
    "queue": 5, "setup": 2, "designer": 10, "architect": 8, "level_generator": 4,
    "art_director": 6, "coder": 20, "persist_files": 1, "ir_assembler": 2, "qa": 5,
    "localization": 4, "generate_audio": 7, "integrate_godot": 3, "playtest": 12,
    "commit": 1, "prepare_export": 2, "export_queue": 3, "export": 9,
}


class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 1, tzinfo=UTC)
        self.seconds = SECONDS.copy()
        self.probes = {}
        self.readings = defaultdict(list)

    def __call__(self):
        return self.now


async def status(api, pid):
    response = await api.get(f"{GEN}/status/{pid}")
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
async def api(ownership_db, bearer_for, offline_audio):
    await BillingService().change_plan(1, "diamond", "signup")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost",
                                 headers=bearer_for(1)) as http:
        yield http


@pytest.fixture
def clock(api, memory_progress, monkeypatch):
    """Advance time inside real production calls. No progress events are fabricated."""
    clock = Clock()
    monkeypatch.setattr(memory_progress, "clock", clock)
    project = None

    def time_call(owner, name, stage):
        original = getattr(owner, name)

        async def timed(*args, **kwargs):
            nonlocal project
            if stage == "queue":
                project = kwargs["project_id"]
            duration = clock.seconds[stage]
            if isinstance(duration, list):
                duration = duration.pop(0)
            if stage in clock.probes:
                elapsed = clock.probes[stage]
                clock.now += timedelta(seconds=elapsed)
                clock.readings[stage].append(await status(api, project))
                duration -= elapsed
            clock.now += timedelta(seconds=duration)
            return await original(*args, **kwargs)

        monkeypatch.setattr(owner, name, timed)

    time_call(OrchestratorService, "run_generation", "queue")
    time_call(WorkspaceManager, "create_workspace", "setup")
    time_call(generation, "settle_run", "prepare_export")
    time_call(get_export_service(), "process_queue", "export_queue")
    time_call(get_export_service(), "export_project", "export")
    for node in OrchestratorService._PROGRESS_NODES:
        if node in SECONDS:
            time_call(OrchestratorService, f"_run_{node}", node)
    return clock


@pytest.fixture
def start(api, clock, prepare_generation):
    async def run(*, retry=False, prompt=None, edit=None, **changes):
        play = AsyncMock(side_effect=[FAIL, PASS] if retry else [PASS])
        prepare_generation(play, retry=retry, from_prompt=prompt is not None)
        route = f"/{edit}/edit" if edit else "/start"
        body = {**WIZARD, **changes}
        if prompt:
            route, body = "/start-prompt", {"text_description": prompt}
        result = await api.post(GEN + route, json=body)
        assert result.status_code == 200, result.text
        assert play.await_count == (2 if retry else 1)
        return result.json()

    return run


async def test_cold_then_measured_retry_and_ready(api, start, clock, ownership_db):
    clock.probes = {"queue": 2, "designer": 3, "coder": 5, "playtest": 2,
                    "prepare_export": 1, "export_queue": 1, "export": 4}
    cold = await start(prompt="Explore the forest trail")
    assert cold["estimated_time_seconds"] is None
    assert all(v["estimated_time_seconds"] is None for rows in clock.readings.values() for v in rows)
    assert (await status(api, cold["project_id"]))["estimated_time_seconds"] == 0
    async with ownership_db() as db:
        sample = (await db.scalars(select(GenerationTimingSample))).one()
        assert sample.seconds == {key: [seconds] for key, seconds in SECONDS.items()}

    clock.readings.clear()
    clock.seconds["coder"] = [20, 12]
    warm = await start(prompt="A different forest", retry=True)
    assert warm["estimated_time_seconds"] == sum(SECONDS.values()) == 104
    assert {stage: [row["estimated_time_seconds"] for row in rows] for stage, rows in clock.readings.items()} == {
        "queue": [102], "designer": [94], "coder": [64, 64], "playtest": [25, 25],
        "prepare_export": [13], "export_queue": [11], "export": [5],
    }
    assert clock.readings["queue"][0]["status"] == "pending"
    second = clock.readings["coder"][1]
    assert (second["attempt_number"], second["current_agent"]) == (2, "coder")
    assert second["progress"] >= clock.readings["playtest"][0]["progress"]
    exporting = clock.readings["export"][0]
    assert (exporting["status"], exporting["web_export"]["status"]) == ("completed", "exporting")
    final = await status(api, warm["project_id"])
    assert (final["web_export"]["status"], final["estimated_time_seconds"]) == ("ready", 0)
    async with ownership_db() as db:
        last = await db.scalar(select(GenerationTimingSample).order_by(GenerationTimingSample.id.desc()))
        assert last.seconds["coder"] == [20, 12]
        assert last.seconds["commit"] == [1]

    # The next retry uses its own 12 s measurement, without changing first attempts.
    clock.seconds["coder"] = 20
    clock.readings.clear()
    again = await start(retry=True)
    assert again["estimated_time_seconds"] == 104
    assert [row["estimated_time_seconds"] for row in clock.readings["coder"]] == [64, 56]


async def test_medians_profile_isolation_and_overrun(start, clock, monkeypatch):
    first = await start()
    clock.seconds["designer"] = 20
    assert (await start())["estimated_time_seconds"] == 104
    clock.seconds["designer"] = 200
    assert (await start())["estimated_time_seconds"] == 109
    clock.seconds["export"] = 15
    clock.probes = {"export": 12}
    assert (await start(project_name="Another title"))["estimated_time_seconds"] == 114
    assert clock.readings["export"][0]["estimated_time_seconds"] is None
    assert (await start(edit=first["project_id"]))["estimated_time_seconds"] is None
    assert (await start(scale="large"))["estimated_time_seconds"] is None
    with monkeypatch.context() as patch:
        patch.setattr(get_settings(), "llm_coder_model", "other-model")
        assert (await start())["estimated_time_seconds"] is None
    monkeypatch.setattr(get_settings(), "gpu_backend", "other-device")
    assert (await start())["estimated_time_seconds"] is None


async def test_missing_stage_and_failed_export(api, start, clock, ownership_db, web_cli, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(web_cli, "side_effect", RuntimeError("export failed"))
        failed = await start()
    view = await status(api, failed["project_id"])
    assert view["web_export"]["status"] == "failed" and view["estimated_time_seconds"] is None
    assert (await start())["estimated_time_seconds"] is None
    async with ownership_db.begin() as db:
        sample = (await db.scalars(select(GenerationTimingSample))).one()
        sample.seconds = {k: v for k, v in sample.seconds.items() if k != "coder"}
    clock.probes = {"coder": 2, "playtest": 2}
    assert (await start())["estimated_time_seconds"] is None
    assert clock.readings["coder"][0]["estimated_time_seconds"] is None
    assert clock.readings["playtest"][0]["estimated_time_seconds"] == 25


async def test_legacy_snapshot_without_timing(api, ownership_db, prepare_generation, monkeypatch):
    graph = prepare_generation()
    async with ownership_db.begin() as db:
        project = Project(name="Legacy", user_id=1)
        db.add(project)
        await db.flush()
        pid = project.id
    legacy = {"project_id": pid, "status": "running", "progress_pct": 35, "current_stage": "architect",
              "updated_at": "2025-01-01T00:00:00", "events": [{"stage": "architect", "progress_pct": 35}]}
    service = ProgressService(db_load_hook=AsyncMock(return_value=legacy))
    monkeypatch.setattr(graph, "progress_service", service)
    data = await status(api, pid)
    assert (data["progress"], data["current_agent"], data["estimated_time_seconds"]) == (35, "architect", None)


async def test_manual_export_retry_resets_wait(api, start, clock, web_cli, monkeypatch, ownership_db):
    await start()
    with monkeypatch.context() as patch:
        patch.setattr(web_cli, "side_effect", RuntimeError("export failed"))
        failed = await start()
    pid = failed["project_id"]
    assert (await status(api, pid))["estimated_time_seconds"] is None
    clock.now += timedelta(hours=5)
    clock.probes = {"export_queue": 1, "export": 4}
    retry = await api.post("/api/v1/export/request", json={
        "project_id": pid, "run_id": failed["run_id"], "platform": "web",
    })
    assert retry.status_code == 200
    assert clock.readings["export_queue"][0]["estimated_time_seconds"] == 11
    assert clock.readings["export"][0]["estimated_time_seconds"] == 5
    assert (await status(api, pid))["estimated_time_seconds"] == 0
    async with ownership_db() as db:
        assert (await db.scalars(select(GenerationTimingSample))).one().seconds["export"] == [9]


async def test_durable_snapshot_and_rechecked_readiness(api, start, memory_progress, monkeypatch):
    from backend.core import paths

    monkeypatch.setattr(memory_progress, "_db_persist_hook", None)
    run = await start()
    pid = run["project_id"]
    stored = await ProgressService().get_progress(pid)
    assert stored.timing.run_id == run["run_id"]
    assert stored.timing.measured["queue"] == [5]
    assert stored.timing.measured["commit"] == [1]
    assert stored.started_at == "2026-12-01T00:00:00+00:00"
    monkeypatch.setattr(generation.get_orchestrator(), "get_status", AsyncMock(return_value=None))
    ready = await status(api, pid)
    assert ready["estimated_time_seconds"] == 0
    bundle = paths.project_exports(pid, 1) / ready["web_export"]["job_id"]
    (bundle / f"{pid}_web.pck").unlink()
    unavailable = await status(api, pid)
    assert unavailable["web_export"]["status"] == "failed"
    assert unavailable["estimated_time_seconds"] is None


async def test_old_schema_without_samples_still_publishes(api, start, ownership_db):
    # Simulate the interval before the next schema initialization on a test-only SQLite database.
    async with ownership_db.begin() as db:
        connection = await db.connection()
        await connection.run_sync(GenerationTimingSample.__table__.drop)
    run = await start()
    assert run["estimated_time_seconds"] is None
    data = await status(api, run["project_id"])
    assert data["web_export"]["status"] == "ready" and data["estimated_time_seconds"] == 0
