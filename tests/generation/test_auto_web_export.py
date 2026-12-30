"""Authenticated HTTP starts through the graph, export queue, preview and download."""
import asyncio
import json
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock, Mock
from zipfile import ZipFile

import httpx
import pytest
from sqlalchemy import select

from backend.api import generation
from backend.core import paths
from backend.main import app
from backend.models.schemas import Project, TokenLedger
from backend.schemas.agent_schemas import PlaytestReport
from backend.services.billing_service import BillingService
from backend.services.export_service import get_export_service

GEN = "/api/v1/generation"
EXPORT = "/api/v1/export"
PROMPT = {"text_description": "Find the forest gate"}
PASS = PlaytestReport(success=True, stability_score=95)
FAIL = PlaytestReport(success=False, stability_score=10)


@pytest.fixture
async def api(ownership_db, bearer_for, offline_audio):
    await BillingService().change_plan(1, "premium", "signup")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost",
                                 headers=bearer_for(1)) as http:
        yield http


async def status(http, pid):
    response = await http.get(f"{GEN}/status/{pid}")
    assert response.status_code == 200, response.text
    return response.json()


async def unavailable(http, pid):
    assert (await http.post(f"{GEN}/{pid}/preview")).status_code == 501
    for meta in (False, True):
        assert (await http.get(f"{GEN}/{pid}/download", params={"meta": meta})).status_code == 501


async def test_worker_dispatch_through_start_and_manual_export(api, prepare_generation, worker_socket, web_cli):
    """Keep the real graph, agent, export queue and IPC. Script only the worker's CLI."""
    graph = prepare_generation(from_prompt=True)
    export = worker_socket.side_effect
    stages = []

    async def simulate(command, project, env, log):
        assert (project / "modules/gate.gd").is_file()
        if "--script" in command:
            stages.append("bot")
            scenario = json.loads(Path(command[-2]).read_bytes())
            observation = {
                "scene": "res://scenes/levels/main_level.tscn", "frames_rendered": scenario["max_frames"],
                "actions_executed": [step["action"] for step in scenario["steps"]],
                "player_displacement": 32, "fps_avg": 60, "fps_min": 60, "has_start_point": True,
                "has_end_point": True, "has_line_of_sight": True, "has_items": False,
                "has_dialogues": False, "has_quests": False,
            }
            frame = paths.REPO_ROOT / "tests/live/artifacts/h10/loop/frame-1.png"
            for tick in (1, scenario["max_frames"]):
                (Path(command[-1]) / f"frame-{tick}.png").write_bytes(frame.read_bytes())
            log.write_text("BotPlayer:report " + json.dumps(observation))
            return 0
        stages.append(command[4])
        return await export(command, project, env, log)

    worker_socket.side_effect = simulate
    run = (await api.post(GEN + "/start-prompt", json=PROMPT)).json()
    pid = run["project_id"]
    state = await graph.get_checkpoint_state("1", pid)
    report = state["playtest_report"]
    assert report.success and "BotPlayer:report " in Path(report.log_paths[-1]).read_text()
    expected = paths.REPO_ROOT / "tests/live/artifacts/h10/loop/frame-1.png"
    assert Path(report.screenshots[0]).read_bytes() == expected.read_bytes()
    automatic = (await status(api, pid))["web_export"]
    assert automatic["status"] == "ready"
    response = await api.post(EXPORT + "/request", json={"project_id": pid, "platform": "web", "debug": True})
    assert response.status_code == 200 and response.json()["job_id"] != automatic["job_id"]
    job = (await api.get(f"{EXPORT}/status/{response.json()['job_id']}")).json()
    assert job["status"] == "completed" and job["result"]["godot_version"] == "4.3.stable"
    assert stages == ["--import", "bot", "--import", "--export-release", "--import", "--export-debug"]


async def test_auto_export_only_after_accepted_attempt(api, prepare_generation, web_cli, bearer_for):
    play = AsyncMock(side_effect=[FAIL, PASS])
    graph = prepare_generation(play, retry=True, from_prompt=True)
    run = (await api.post(GEN + "/start-prompt", json=PROMPT)).json()
    pid = run["project_id"]
    assert play.await_count == 2 and web_cli.await_count == 2  # one import + one export
    data = await status(api, pid)
    web = data["web_export"]
    assert data["status"] == "completed" and web["status"] == "ready" and web["run_id"] == run["run_id"]
    job = web["job_id"]
    export = (await api.get(f"{EXPORT}/status/{job}")).json()
    assert export["status"] == "completed" and export["run_id"] == run["run_id"]
    project = get_export_service().get_job_status(job).config.project_path
    assert (project / "modules/bridge.gd").is_file() and not (project / "modules/gate.gd").exists()
    assert (await api.get(f"{EXPORT}/status/{job}", headers=bearer_for(2))).status_code == 404
    preview = f"{GEN}/{pid}/preview"
    meta = (await api.post(preview)).json()
    assert meta["web_export"] == web and f"/{job}/" in meta["preview_url"]
    assert "source_download_action" not in meta
    url = httpx.URL(meta["preview_url"])
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), cookies=api.cookies) as player:
        assert (await player.get(url)).status_code == 200
        assert (await player.get(url.join(f"{pid}_web.pck"))).content == b"GDPC"
    for other in (2, 3):
        assert (await api.post(preview, headers=bearer_for(other))).status_code == 404
        assert (await api.get(url, headers=bearer_for(other))).status_code == 404
        assert (await api.get(f"{GEN}/{pid}/download", headers=bearer_for(other))).status_code == 404
    assert (await api.get(f"{GEN}/{pid}/download?format=source")).status_code == 403
    graph.get_status = AsyncMock(return_value=None)  # Simulate lost progress, independently of publication.
    assert (await status(api, pid))["web_export"] == web
    # Revalidate on read. Losing a sidecar invalidates even a previously pinned URL.
    root = paths.project_exports(pid, 1)
    (root / job / f"{pid}_web.wasm").unlink()
    (root / "old.zip").write_bytes(b"old")
    assert (await status(api, pid))["web_export"]["status"] == "failed"
    await unavailable(api, pid)
    assert (await api.get(url)).status_code == 404


@pytest.mark.parametrize("failure", ["missing-wasm", "missing-pck", "bad-magic", "exception", "queue"])
async def test_failed_export_retries_frozen_source_without_new_debit(
    api, prepare_generation, web_cli, ownership_db, bearer_for, failure, monkeypatch,
):
    play = AsyncMock(return_value=PASS)
    prepare_generation(play, from_prompt=True)
    engine = get_export_service()
    real_cli = web_cli.side_effect

    async def broken(project, mode, *args):
        await real_cli(project, mode, *args)
        if mode == "--import":
            return
        html = Path(args[-1])
        if failure.startswith("missing-"):
            html.with_suffix("." + failure.split("-")[1]).unlink()
        elif failure == "bad-magic":
            html.with_suffix(".pck").write_bytes(b"corrupt")

    with monkeypatch.context() as patch:
        if failure == "exception":
            patch.setattr(engine, "export_project", AsyncMock(side_effect=RuntimeError("crash")))
        elif failure == "queue":
            patch.setattr(engine, "queue_export", AsyncMock(side_effect=RuntimeError("queue unavailable")))
        else:
            patch.setattr(web_cli, "side_effect", broken)
        run = (await api.post(GEN + "/start-prompt", json=PROMPT)).json()
    pid = run["project_id"]
    data = await status(api, pid)
    web = data["web_export"]
    assert data["status"] == "completed" and web["status"] == "failed"
    assert (await api.get(f"{EXPORT}/status/{web['job_id']}")).json()["status"] == "failed"
    assert not engine.active_jobs
    await unavailable(api, pid)
    assert (await api.get(f"/games/{pid}/{web['job_id']}/{pid}_web.html")).status_code == 404
    request = {"project_id": pid, "run_id": run["run_id"], "platform": "web"}
    assert (await api.post(EXPORT + "/request", json=request, headers=bearer_for(2))).status_code == 404

    # A mutable workspace is not an acceptable retry source.
    (paths.godot_project_path(pid) / "modules/gate.gd").write_text("changed after playtest")
    inputs = []

    async def observe(project, *args):
        inputs.append((project / "modules/gate.gd").read_text())
        await real_cli(project, *args)

    web_cli.side_effect = observe
    retry = await api.post(EXPORT + "/request", json=request)
    assert retry.status_code == 200 and retry.json()["job_id"] != web["job_id"]
    assert inputs == ["extends Node\n# gate from coder\n"] * 2
    assert (await status(api, pid))["web_export"] == {
        "status": "ready", "job_id": retry.json()["job_id"], "run_id": run["run_id"],
    }
    assert (await api.post(f"{GEN}/{pid}/preview")).status_code == 200
    play.assert_awaited_once()
    async with ownership_db() as db:
        debit, = (await db.scalars(select(TokenLedger).where(TokenLedger.project_id == pid))).all()
        assert (debit.token_type, debit.delta) == ("generation", -1)


async def test_late_job_cannot_replace_edit(api, prepare_generation, web_cli, ownership_db, caplog):
    playing, accept, exporting, release = (asyncio.Event() for _ in range(4))

    async def play(config):
        playing.set()
        await accept.wait()
        return PASS

    graph = prepare_generation(play, from_prompt=True)
    cli = web_cli.side_effect

    async def slow_first(project, mode, *args):
        if mode == "--import":
            return
        first = not exporting.is_set()
        if first:
            exporting.set()
            await release.wait()
        await cli(project, mode, *args)
        Path(args[-1]).with_suffix(".pck").write_bytes(b"GDPC-old" if first else b"GDPC-edit")

    web_cli.side_effect = slow_first
    task = asyncio.create_task(api.post(GEN + "/start-prompt", json=PROMPT))
    try:
        await asyncio.wait_for(playing.wait(), 10)
        async with ownership_db() as db:
            pid = await db.scalar(select(Project.id))
        data = await status(api, pid)
        assert data["status"] == "running" and data["web_export"]["status"] == "waiting"
        assert "get_status failed" not in caplog.text
        assert not web_cli.await_count
        accept.set()
        await asyncio.wait_for(exporting.wait(), 10)
        data = await status(api, pid)
        old = data["web_export"]
        assert data["status"] == "completed" and old["status"] == "exporting"
        await unavailable(api, pid)
        request = {"project_id": pid, "run_id": old["run_id"], "platform": "web"}
        assert (await api.post(EXPORT + "/request", json=request)).status_code == 409
        state = await graph.get_checkpoint_state("1", pid)
        prepare_generation(AsyncMock(return_value=PASS))
        edit = await api.post(f"{GEN}/{pid}/edit", json=state["wizard_input"].model_dump(mode="json"))
        assert edit.status_code == 200, edit.text
        new = (await status(api, pid))["web_export"]
        assert new["status"] == "ready" and new["run_id"] == edit.json()["run_id"] != old["run_id"]
        assert new["job_id"] != old["job_id"]
    finally:
        accept.set()
        release.set()
        assert (await task).status_code == 200
    assert (await api.post(EXPORT + "/request", json=request)).status_code == 409
    assert (await status(api, pid))["web_export"] == new
    # The edit retired the frozen source while its older worker was still exporting.
    assert not (paths.project_exports(pid, 1) / old["job_id"]).exists()
    assert (await api.get(f"/games/{pid}/{old['job_id']}/{pid}_web.html")).status_code == 404
    url = (await api.post(f"{GEN}/{pid}/preview")).json()["preview_url"]
    assert f"/{new['job_id']}/" in url
    with ZipFile(BytesIO((await api.get(f"{GEN}/{pid}/download")).content)) as archive:
        assert archive.read(f"{pid}_web.pck") == b"GDPC-edit"
    assert await BillingService().get_balance(1) == {"generation": 1, "edit": 3}


async def test_rejected_playtest_never_exports(api, prepare_generation, web_cli):
    prepare_generation(AsyncMock(return_value=FAIL), retry=True, from_prompt=True)
    run = (await api.post(GEN + "/start-prompt", json=PROMPT)).json()
    pid = run["project_id"]
    data = await status(api, pid)
    assert data["status"] == "failed" and data["web_export"]["status"] == "blocked"
    assert (await api.post(EXPORT + "/request", json={"project_id": pid, "platform": "web"})).status_code == 409
    web_cli.assert_not_awaited()
    assert await BillingService().get_balance(1) == {"generation": 2, "edit": 4}


async def test_retry_after_source_staging_error(api, prepare_generation, monkeypatch):
    play = AsyncMock(return_value=PASS)
    prepare_generation(play, from_prompt=True)
    with monkeypatch.context() as patch:
        patch.setattr(generation, "snapshot_source", Mock(side_effect=OSError("disk full")))
        run = (await api.post(GEN + "/start-prompt", json=PROMPT)).json()
    pid = run["project_id"]
    assert (await status(api, pid))["web_export"]["status"] == "failed"
    response = await api.post(EXPORT + "/request", json={"project_id": pid, "run_id": run["run_id"], "platform": "web"})
    assert response.status_code == 200 and (await status(api, pid))["web_export"]["status"] == "ready"
    play.assert_awaited_once()
    assert await BillingService().get_balance(1) == {"generation": 1, "edit": 4}
