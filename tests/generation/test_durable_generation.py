"""Authenticated admissions, independent executors, SQLite, real graph and workspace Git."""
import asyncio
import threading
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select

from backend.api import generation
from backend.core import paths
from backend.db import session
from backend.db.generation import LeaseLost, current_lease
from backend.main import create_app
from backend.models.schemas import (
    GenerationJob, GenerationProgressRecord, Project, ProjectTokenReservation, ProjectWebBuild, TokenLedger,
)
from backend.schemas.agent_schemas import PlaytestReport
from backend.services import progress_service
from backend.services.billing_service import BillingService
from backend.services.generation_worker import GenerationWorker

GEN = "/api/v1/generation"
WIZARD = {
    "genre": "adventure", "perspective": "top_down", "art_style": "pixel", "setting": "forest",
    "scale": "small", "text_description": "Explore the forest trail", "project_name": "Forest trail",
}
PASS = PlaytestReport(success=True, stability_score=95)


@pytest.fixture
async def api(ownership_db, bearer_for, offline_audio, monkeypatch):
    await BillingService().change_plan(1, "premium", "signup")
    monkeypatch.setattr(session, "_session_factory", ownership_db)
    transport = httpx.ASGITransport(app=create_app(), raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=bearer_for(1)) as http:
        yield http


@pytest.fixture
def admit(api, monkeypatch):
    async def accept(route="/start", body=WIZARD):
        # Lose the HTTP dispatch after commit, before any worker gets to claim.
        with monkeypatch.context() as patch:
            hint = AsyncMock()
            patch.setattr(GenerationWorker, "run_once", hint)
            response = await api.post(GEN + route, json=body)
        assert response.status_code == 200, response.text
        run = response.json()
        hint.assert_awaited_once_with(run["run_id"])
        return run["project_id"], run["run_id"]
    return accept


def restart(prepare_generation, monkeypatch, play):
    """Replace the entire graph, MemorySaver and progress cache, retaining only disk and SQL."""
    graph = prepare_generation(play)
    service = progress_service.ProgressService()
    monkeypatch.setattr(progress_service, "_progress_service", service)
    graph.progress_service = service
    return graph


async def expire(db_factory, operation_id):
    async with db_factory.begin() as db:
        job = await db.get(GenerationJob, operation_id)
        assert job.status == "running" and job.lease_id
        job.lease_until = 0


async def status(api, pid):
    response = await api.get(f"{GEN}/status/{pid}")
    assert response.status_code == 200, response.text
    return response.json()


async def assert_finished(db_factory, pid, operation_id, attempts):
    async with db_factory() as db:
        job = await db.get(GenerationJob, operation_id)
        assert job.status == "completed" and job.attempts == attempts
        assert job.lease_id is None and job.lease_until is None and job.checkpoint is None
        assert await db.get(ProjectTokenReservation, pid) is None
        assert (await db.get(Project, pid)).status == "ready"
        web = await db.get(ProjectWebBuild, pid)
        assert web.status == "ready" and web.run_id == operation_id
        debits = (await db.execute(select(TokenLedger.ref_id, TokenLedger.delta)
                                  .where(TokenLedger.project_id == pid))).all()
        assert debits == [(operation_id, -1)]


async def test_admission_rolls_back_together(api, memory_progress, monkeypatch, ownership_db):
    original = memory_progress.queue_run
    staged = []

    async def interrupt(db, **kwargs):
        await original(db, **kwargs)
        await db.flush()
        assert (await db.get(GenerationJob, kwargs["run_id"])).status == "queued"
        assert (await db.get(ProjectTokenReservation, kwargs["project_id"])).operation_id == kwargs["run_id"]
        staged.append(kwargs["run_id"])
        raise RuntimeError("interrupted admission")

    monkeypatch.setattr(memory_progress, "queue_run", interrupt)
    assert (await api.post(GEN + "/start", json=WIZARD)).status_code == 500
    assert len(staged) == 1
    async with ownership_db() as db:
        for model in (GenerationJob, ProjectTokenReservation, Project, GenerationProgressRecord, ProjectWebBuild):
            assert not (await db.scalars(select(model))).all()
    assert await BillingService().get_balance(1) == {"generation": 2, "edit": 4}


async def test_new_app_recovers_accepted_prompt_without_another_request(
    api, admit, ownership_db, prepare_generation, monkeypatch, bearer_for,
):
    first = prepare_generation(from_prompt=True)
    pid, op = await admit("/start-prompt", {"text_description": "Пазл"})
    async with ownership_db() as db:
        job = await db.get(GenerationJob, op)
        assert job.attempts == 0 and job.status == "queued" and job.wizard["genre"] == "puzzle"
        assert (await db.get(ProjectTokenReservation, pid)).operation_id == op
    play = AsyncMock(return_value=PASS)
    graph = restart(prepare_generation, monkeypatch, play)
    assert first.graph.checkpointer is not graph.graph.checkpointer
    assert (await status(api, pid))["status"] == "pending"
    assert (await api.get(f"{GEN}/status/{pid}", headers=bearer_for(2))).status_code == 404

    app = create_app()
    async with app.router.lifespan_context(app), asyncio.timeout(10):
        while (await status(api, pid))["web_export"]["status"] != "ready":
            await asyncio.sleep(0.03)
    play.assert_awaited_once()
    state = await graph.get_checkpoint_state("1", pid)
    assert state["wizard_input"].genre == "puzzle"
    await assert_finished(ownership_db, pid, op, 1)


async def test_one_of_two_workers_wins_and_renews(api, admit, ownership_db, prepare_generation):
    entered, finish = asyncio.Event(), asyncio.Event()

    async def play(config):
        entered.set()
        await finish.wait()
        return PASS

    bot = AsyncMock(side_effect=play)
    prepare_generation(bot)
    pid, op = await admit()
    workers = [GenerationWorker(generation._run_and_settle, lease_seconds=1) for _ in range(2)]
    tasks = [asyncio.create_task(worker.run_once()) for worker in workers]
    try:
        await asyncio.wait_for(entered.wait(), 10)
        async with ownership_db() as db:
            job = await db.get(GenerationJob, op)
            original = job.lease_until
        async with asyncio.timeout(5):
            while True:
                async with ownership_db() as db:
                    renewed = await db.get(GenerationJob, op)
                if renewed.lease_until > original + 1:
                    break
                await asyncio.sleep(0.05)
        assert renewed.lease_id == job.lease_id and renewed.attempts == 1
        assert not await workers[1].run_once(op)
        assert (await status(api, pid))["status"] == "running"
    finally:
        finish.set()
        results = await asyncio.gather(*tasks)
    assert sorted(results) == [False, True]
    bot.assert_awaited_once()
    await assert_finished(ownership_db, pid, op, 1)


async def test_expired_edit_resumes_checkpoint_and_fences_old_playtest(
    api, admit, ownership_db, prepare_generation, monkeypatch, bearer_for, web_cli,
):
    # A legacy project has no prior job, progress row or Web publication.
    async with ownership_db.begin() as db:
        project = Project(name="Legacy", user_id=1, status="ready")
        db.add(project)
        await db.flush()
        pid = project.id
    legacy = paths.godot_project_path(pid)
    legacy.mkdir(parents=True)
    (legacy / "legacy.txt").write_text("keep")
    route = f"/{pid}/edit"
    assert (await api.post(GEN + route, json=WIZARD, headers=bearer_for(2))).status_code == 404
    entered, release = asyncio.Event(), asyncio.Event()
    claims = []

    async def slow(config):
        claims.append(current_lease.get())
        entered.set()
        await release.wait()
        return PlaytestReport(success=False, stability_score=0)

    old = prepare_generation(slow)
    _, op = await admit(route)
    assert op != pid
    task = asyncio.create_task(GenerationWorker(generation._run_and_settle).run_once())
    try:
        await asyncio.wait_for(entered.wait(), 10)
        assert (await api.post(GEN + route, json=WIZARD)).status_code == 409
        await expire(ownership_db, op)
        with pytest.raises(LeaseLost):
            await claims[0].renew(60)
        async with ownership_db() as db:
            assert (await db.get(GenerationJob, op)).checkpoint
            assert (await db.get(ProjectTokenReservation, pid)).operation_id == op
        winner = restart(prepare_generation, monkeypatch, AsyncMock(return_value=PASS))
        assert winner.graph.checkpointer is not old.graph.checkpointer
        winner.designer.execute = AsyncMock(side_effect=AssertionError("designer repeated"))
        winner.coder.execute = AsyncMock(side_effect=AssertionError("coder repeated"))
        assert await GenerationWorker(generation._run_and_settle).run_once()
        winner.designer.execute.assert_not_awaited()
        winner.coder.execute.assert_not_awaited()
        winner.playtester.execute.assert_awaited_once()
        state = await status(api, pid)
        assert state["status"] == "completed" and state["result"]["stability_score"] == 95
        source = (legacy / "modules/gate.gd").read_bytes()
    finally:
        release.set()
        await task
    assert await status(api, pid) == state
    assert (legacy / "modules/gate.gd").read_bytes() == source
    assert (legacy / "legacy.txt").read_text() == "keep"
    assert web_cli.await_count == 2  # one import + one export
    assert await BillingService().get_balance(1) == {"generation": 2, "edit": 3}
    await assert_finished(ownership_db, pid, op, 2)


async def test_restart_after_graph_end_does_not_repeat_playtest(
    api, admit, ownership_db, prepare_generation, monkeypatch,
):
    play = AsyncMock(return_value=PASS)
    prepare_generation(play)
    pid, op = await admit()
    with monkeypatch.context() as patch:
        patch.setattr(generation, "settle_run", AsyncMock(side_effect=asyncio.CancelledError))
        with pytest.raises(asyncio.CancelledError):
            await GenerationWorker(generation._run_and_settle).run_once()
    assert (await status(api, pid))["status"] == "running"
    assert not paths.project_workspace(pid).exists()
    await expire(ownership_db, op)
    recovered = restart(prepare_generation, monkeypatch, play)
    worker = GenerationWorker(generation._run_and_settle)
    assert await worker.run_once()
    assert not await worker.run_once(op)
    play.assert_awaited_once()
    assert (await recovered.get_checkpoint_state("1", pid))["success"]
    assert (paths.godot_project_path(pid) / "modules/gate.gd").is_file()
    await assert_finished(ownership_db, pid, op, 2)


async def test_crash_in_setup_preserves_run_and_queue_clock(
    api, admit, ownership_db, prepare_generation, monkeypatch,
):
    old = prepare_generation()
    pid, op = await admit()
    old.workspace_manager.create_workspace = AsyncMock(side_effect=asyncio.CancelledError)
    with pytest.raises(asyncio.CancelledError):
        await GenerationWorker(generation._run_and_settle).run_once()
    initial = await old.progress_service.load_from_db(pid)
    assert initial.current_stage == "setup"
    await expire(ownership_db, op)
    fresh = restart(prepare_generation, monkeypatch, AsyncMock(return_value=PASS))
    assert await GenerationWorker(generation._run_and_settle).run_once()
    final = await fresh.progress_service.load_from_db(pid)
    assert final.started_at == initial.started_at and final.timing.run_id == op
    assert final.timing.measured["queue"] == initial.timing.measured["queue"]
    await assert_finished(ownership_db, pid, op, 2)


async def test_old_success_cannot_publish_after_new_owner_finishes(
    api, admit, ownership_db, prepare_generation, monkeypatch, web_cli,
):
    # Both processes have access to the same checkpoint store. The first
    # one pauses with a successful END result but has yet to settle it.
    play = AsyncMock(return_value=PASS)
    old = prepare_generation(play)
    pid, op = await admit()
    reached_end, release = asyncio.Event(), threading.Event()
    loop = asyncio.get_running_loop()
    snapshot = generation.snapshot_source

    def delayed(*args, **kwargs):
        snapshot(*args, **kwargs)
        if not reached_end.is_set():
            loop.call_soon_threadsafe(reached_end.set)
            assert release.wait(15)

    monkeypatch.setattr(generation, "snapshot_source", delayed)
    settle = AsyncMock(wraps=generation.settle_run)
    monkeypatch.setattr(generation, "settle_run", settle)
    task = asyncio.create_task(GenerationWorker(generation._run_and_settle).run_once())
    try:
        await asyncio.wait_for(reached_end.wait(), 10)
        await expire(ownership_db, op)
        fresh = restart(prepare_generation, monkeypatch, play)
        fresh._checkpointer_override = old.graph.checkpointer
        assert await GenerationWorker(generation._run_and_settle).run_once()
        published = await status(api, pid)
        assert published["web_export"]["status"] == "ready"
        marker = paths.godot_project_path(pid) / "winner.txt"
        marker.write_text("winner")
        frozen = generation.source_root(pid) / op / "winner.txt"
        frozen.write_text("winner")
    finally:
        release.set()
        await task
    assert marker.read_text() == frozen.read_text() == "winner"
    # The stale lease did not overwrite either marker. S05 invalidates the changed frozen input.
    assert (await status(api, pid))["web_export"]["status"] == "failed"
    frozen.unlink()
    assert await status(api, pid) == published
    settle.assert_awaited_once()
    play.assert_awaited_once()
    assert web_cli.await_count == 2
    await assert_finished(ownership_db, pid, op, 2)
