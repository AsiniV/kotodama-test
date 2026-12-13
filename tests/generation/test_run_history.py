"""Authenticated HTTP runs on the real graph, with only external work scripted."""
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy import select

from backend.api import generation
from backend.db.generation import current_lease
from backend.models.schemas import ArchivedGenerationRun, GenerationJob, GenerationProgressRecord, Project, User
from backend.schemas.agent_schemas import PlaytestReport
from backend.services.billing_service import BillingService
from backend.services.generation_worker import GenerationWorker
from backend.services.progress_service import ProgressEvent, ProgressService
from backend.services.reservation_recovery import reconcile_reservations
from tests.generation import test_durable_generation as durable
from tests.generation.test_durable_generation import GEN, PASS, WIZARD, status

api, admit = durable.api, durable.admit
ADMIN = "/api/v1/admin/generations"


async def get(api, url, **kwargs):
    response = await api.get(url, **kwargs)
    assert response.status_code == 200, response.text
    return response.json()


async def test_generation_two_edits_and_late_event(
    api, admit, prepare_generation, memory_progress, bearer_for, ownership_db,
):
    prepare_generation(AsyncMock(return_value=PASS))
    response = await api.post(f"{GEN}/start", json=WIZARD)
    assert response.status_code == 200
    pid, create = response.json()["project_id"], response.json()["run_id"]
    runs = f"{GEN}/{pid}/runs"
    first = await get(api, f"{runs}/{create}")
    assert first["result"]["stability_score"] == 95

    fail = PlaytestReport(success=False, stability_score=15)
    prepare_generation(AsyncMock(side_effect=[fail, PASS]), retry=True)
    edit = (await api.post(f"{GEN}/{pid}/edit", json=WIZARD)).json()["run_id"]
    second = await get(api, f"{runs}/{edit}")
    assert second["attempt_number"] == 2
    assert {e["attempt_number"] for e in second["events"]} == {1, 2}
    assert (await status(api, pid))["run_id"] == edit

    late = ProgressEvent(run_id=edit, stage="rollback", message="late", progress_pct=98, status="failed")

    async def play(config):
        # Even in a valid worker context, an event from another operation must be rejected.
        lease = current_lease.get()
        before = lease.progress.model_dump()
        await memory_progress.record_event(pid, late)
        assert lease.progress.model_dump() == before
        return PlaytestReport(success=True, stability_score=87)

    prepare_generation(play)
    _, last = await admit(f"/{pid}/edit")
    assert len({create, edit, last}) == 3
    queued = await status(api, pid)
    assert (queued["run_id"], queued["status"], queued["logs"], queued["result"]) == (last, "pending", [], None)
    assert (await get(api, f"{runs}/{last}"))["events"] == []
    await memory_progress.record_event(pid, late)
    assert await status(api, pid) == queued
    assert await GenerationWorker(generation._run_and_settle).run_once(last)
    latest = await status(api, pid)
    third = await get(api, f"{runs}/{last}")
    assert third["result"]["stability_score"] == 87
    assert latest["web_export"]["run_id"] == last
    assert latest["logs"] == [e["message"] for e in third["events"][-50:] if e["message"]]
    for key in ("run_id", "status", "progress", "attempt_number", "result", "current_agent", "error_message"):
        assert latest[key] == third[key]
    await memory_progress.record_event(pid, late)
    assert memory_progress.current(pid).status == "completed"
    await memory_progress.clear(pid)
    await ProgressService().record_event(pid, late)
    assert await status(api, pid) == latest

    history = await get(api, runs)
    assert [(row["run_id"], row["operation"]) for row in history] == [
        (last, "edit"), (edit, "edit"), (create, "generation"),
    ]
    assert all(not row["legacy"] and "events" not in row for row in history)
    assert await get(api, runs + "?limit=1&offset=1") == history[1:2]
    assert await get(api, runs + "?limit=2") == history[:2]
    admin = bearer_for(3)
    assert await get(api, f"{ADMIN}/{pid}/runs", headers=admin) == history
    assert await get(api, f"{ADMIN}/{pid}/status", headers=admin) == latest
    for snapshot in (first, second, third):
        run_id = snapshot["run_id"]
        assert {e["run_id"] for e in snapshot["events"]} == {run_id}
        assert await get(api, f"{runs}/{run_id}") == snapshot
        assert await get(api, f"{ADMIN}/{pid}/runs/{run_id}", headers=admin) == snapshot
        assert "web_export" not in snapshot
    assert (await api.delete(f"{GEN}/{pid}")).status_code == 200
    assert (await api.get(runs)).status_code == 404
    async with ownership_db() as db:
        assert not (await db.scalars(select(ArchivedGenerationRun))).all()


async def test_history_is_project_scoped_even_for_admin(api, ownership_db, bearer_for, prepare_generation):
    await BillingService().change_plan(2, "premium", "signup")
    projects = []
    for user in (1, 2):
        prepare_generation(AsyncMock(return_value=PASS), from_prompt=True)
        response = await api.post(f"{GEN}/start-prompt", headers=bearer_for(user), json={"text_description": "Forest"})
        assert response.status_code == 200
        projects.append(response.json())
    admin = bearer_for(3)
    for user, project in enumerate(projects, 1):
        pid, run = project["project_id"], project["run_id"]
        runs = f"{GEN}/{pid}/runs"
        for path in (runs, f"{runs}/{run}", f"{GEN}/status/{pid}"):
            assert (await api.get(path, headers=bearer_for(user))).status_code == 200
            assert (await api.get(path, headers=bearer_for(3 - user))).status_code == 404
            assert (await api.get(path, headers={"Authorization": ""})).status_code == 401
        other = projects[2 - user]["run_id"]
        assert (await api.get(f"{runs}/{other}", headers=bearer_for(user))).status_code == 404
        assert (await api.get(f"{ADMIN}/{pid}/runs/{other}", headers=admin)).status_code == 404
        assert (await get(api, f"{ADMIN}/{pid}/runs/{run}", headers=admin))["project_id"] == pid
    async with ownership_db.begin() as db:
        (await db.get(User, 3)).is_superuser = False
    assert (await api.get(f"{ADMIN}/{pid}/runs/{run}", headers=admin)).status_code == 403
    assert (await api.get(runs, headers=admin)).status_code == 404


@pytest.mark.parametrize("timed", [False, True])
async def test_legacy_snapshot_survives_edit_without_invented_events(api, ownership_db, prepare_generation, timed):
    pid = str(uuid4())
    data = {"project_id": pid, "status": "failed", "current_stage": "coder", "progress_pct": 45,
            "attempt_number": 2, "error_message": "old failure", "result_snapshot": {"success": False}}
    key = "legacy"
    if timed:
        key = str(uuid4())
        data["timing"] = {"run_id": key, "profile": "old", "since": "2026-01-01T00:00:00Z"}
        data["events"] = [{"stage": "coder", "progress_pct": 45, "attempt_number": 2, "message": "saved"}]
    async with ownership_db.begin() as db:
        db.add(Project(id=pid, name="Legacy", user_id=1, status="ready"))
        db.add(GenerationProgressRecord(project_id=pid, status="failed", progress_json=data))
    prepare_generation(AsyncMock(return_value=PASS))
    runs = f"{GEN}/{pid}/runs"
    old = await get(api, f"{runs}/{key}")
    assert old["legacy"] and old["operation"] is None and old["started_at"] is None
    assert (old["attempt_number"], old["progress"], old["error_message"]) == (2, 45, "old failure")
    assert old["result"] == {"success": False}
    assert [e["message"] for e in old["events"]] == (["saved"] if timed else [])
    assert all(e["timestamp"] is None and e["attempt_number"] == 2 for e in old["events"])
    assert (await status(api, pid))["logs"] == (["saved"] if timed else [])
    new = (await api.post(f"{GEN}/{pid}/edit", json=WIZARD)).json()["run_id"]
    assert (await status(api, pid))["run_id"] == new
    assert [r["run_id"] for r in await get(api, runs)] == [new, key]
    assert await get(api, f"{runs}/{key}") == old


async def test_aborted_edit_does_not_rotate_history(api, prepare_generation, memory_progress, monkeypatch):
    prepare_generation(AsyncMock(return_value=PASS))
    pid = (await api.post(f"{GEN}/start", json=WIZARD)).json()["project_id"]
    runs = f"{GEN}/{pid}/runs"
    original = await get(api, runs)
    queue = memory_progress.queue_run
    staged = []

    async def interrupt(db, **kwargs):
        await queue(db, **kwargs)
        await db.flush()
        staged.append(await db.scalar(select(ArchivedGenerationRun.run_id)))
        raise RuntimeError("interrupted edit")

    monkeypatch.setattr(memory_progress, "queue_run", interrupt)
    assert (await api.post(f"{GEN}/{pid}/edit", json=WIZARD)).status_code == 500
    assert staged == [original[0]["run_id"]]
    assert await get(api, runs) == original
    assert (await status(api, pid))["run_id"] == original[0]["run_id"]


async def test_reconciled_edit_remains_a_failure_without_synthetic_events(
    api, admit, prepare_generation, ownership_db, monkeypatch,
):
    graph = prepare_generation(AsyncMock(return_value=PASS))
    pid = (await api.post(f"{GEN}/start", json=WIZARD)).json()["project_id"]
    _, edit = await admit(f"/{pid}/edit")
    async with ownership_db.begin() as db:
        (await db.get(GenerationJob, edit)).status = "failed"
    assert await reconcile_reservations() == 1
    with monkeypatch.context() as patch:
        patch.setattr(graph, "get_status", AsyncMock(side_effect=RuntimeError("checkpoint unavailable")))
        fallback = await status(api, pid)
    assert fallback["run_id"] == edit and fallback["status"] == "failed" and fallback["logs"] == []
    _, latest = await admit(f"/{pid}/edit")
    failed = await get(api, f"{GEN}/{pid}/runs/{edit}")
    assert failed["operation"] == "edit" and failed["status"] == "failed" and failed["events"] == []
    assert failed["result"] == fallback["result"]
    assert (await status(api, pid))["run_id"] == latest
