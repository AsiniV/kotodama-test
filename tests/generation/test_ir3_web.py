"""H12. Real owner, job, graph, IPC, settlement and bundle. Only inference and worker CLI are scripted."""

import asyncio
import hashlib
import json
import shutil
from functools import partial
from io import BytesIO
from pathlib import Path
from unittest.mock import AsyncMock
from zipfile import ZipFile

import httpx
import pytest
from sqlalchemy import select

from backend.api import generation
from backend.core import paths
from backend.main import app
from backend.models.schemas import GenerationJob, ProjectTokenReservation, TokenLedger
from backend.services import llm_client, orchestration
from backend.services.billing_service import BillingService
from backend.services.generation_worker import GenerationWorker
from backend.services.godot_v3.route import DRIVER, REPORT
from backend.services.web_build import source_root
from tests.generation.conftest import WIZARD
from tests.generation.test_auto_web_export import EXPORT, GEN, status, unavailable
from tests.generation.test_durable_generation import assert_finished, expire, restart
from tests.generation.test_ir3_planner import proposal
from tests.live.ir3_planner import CASES

START = GEN + "/start-prompt"


def observations(case, reverse, problem):
    """Fixed observations independent of the runtime IR, measured in local coordinates."""
    a, b = case.start, case.target
    owner, token = case.owner, case.token
    operation = f"grant_token:{owner}:{token}:1"
    target = ["target", owner, "player"]
    left, right = ("move_right", "move_left") if reverse else ("move_left", "move_right")
    side = 1 if reverse else -1
    zero = [0, 0, 0]
    touch = [1.25 * side, 0, -1.25 * side]
    samples = []

    def step(action, ticks, zone, position, events, areas=(), contacts=()):
        paid = len(samples) >= 2
        samples.append(
            {
                "action": action,
                "ticks": ticks,
                "actor": "player",
                "zone": zone,
                "state_zone": zone,
                "position": position,
                "camera": "isometric" if zone == a else "follow",
                "hud": f"Tokens: {int(paid)}",
                "events": events,
                "areas": areas,
                "contacts": contacts,
                "inventory": {token: 1} if paid else {},
                "operations": [operation] if paid else [],
            }
        )

    step("", 0, a, zero, [["load", a]])
    step(left, 46, a, touch, [], [owner], [owner])
    step("interact", 10, a, touch, [["grant", owner, "player", "grant_token", token, operation], target])
    step(right, 92, a, [-2 * side, 0, 2 * side], [], [case.door])
    step("interact", 24, b, zero, [["load", b], ["zone", a, b, "ok"]])
    step(left, 48, b, [2.4 * side, 0, 0], [], [case.back])
    step("interact", 24, a, zero, [["load", a], ["zone", b, a, "ok"]])
    step(left, 46, a, touch, [], [owner], [owner])
    step("interact", 10, a, touch, [target])
    if problem == "door":
        samples[4].update(zone=a, state_zone=a, events=[["zone", a, b, "resource"]])
    elif problem == "return":
        samples[6]["events"] = []
    elif problem == "token":
        samples[-1]["inventory"][token] = 2
    elif problem == "camera":
        samples[5]["camera"] = "isometric"
    elif problem == "hud":
        samples[6]["hud"] = ""
    return {
        "scene": "res://scenes/room_3d.tscn",
        "display": "X11",
        "time_scales": [1],
        "samples": samples,
        "trailing_events": [],
    }


@pytest.mark.parametrize("problem", [None, "mirror", "door", "return", "token", "camera", "hud", "log"])
async def test_ir3_web(problem, ownership_db, bearer_for, prepare_generation, worker_socket, monkeypatch):
    reverse = problem == "mirror"
    case = CASES[int(reverse)]
    answer = proposal(case)
    answer["plan"]["counter_side"] = "right" if reverse else "left"
    graph = prepare_generation()
    await BillingService().change_plan(1, "premium", "signup")
    client = llm_client.LLMClient(backend="openai", openai_base_url="http://provider/v1", openai_api_key="")
    monkeypatch.setattr(llm_client, "get_llm_client", AsyncMock(return_value=client))
    audio = AsyncMock(side_effect=AssertionError("unexpected 2D media"))
    monkeypatch.setattr(orchestration, "prepare_audio", audio)
    prompts, stages, worlds = [], [], []
    export = worker_socket.side_effect

    def respond(request):
        prompts.append(json.loads(request.content)["messages"][-1]["content"])
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}}]})

    async def simulate(command, project, env, log):
        assert not (project / "scenes/levels").exists()
        assert (project / "scenes/room_3d.tscn").is_file()
        worlds.append(json.loads((project / "data/world_3d.json").read_bytes())["world_id"])
        bot = project / "scripts/bot_player/bot_player.gd"
        stages.append(log.name)
        if log.name == "import.log":
            log.write_text("Godot import")
        elif log.name == "bot.log":
            assert bot.read_bytes() == DRIVER.read_bytes()
            trace = observations(case, reverse, problem)
            scenario = json.loads(Path(command[-2]).read_bytes())
            assert scenario["route"] == [{"action": s["action"], "ticks": s["ticks"]} for s in trace["samples"][1:]]
            log.write_text(REPORT + json.dumps(trace) + ("\nERROR: late" if problem == "log" else ""))
            for frame in (1, scenario["max_frames"]):
                source = paths.REPO_ROOT / "tests/live/artifacts/h10/loop/frame-1.png"
                shutil.copyfile(source, Path(command[-1]) / f"frame-{frame}.png")
        else:
            assert not bot.exists() and "--export-release" in command
            assert (project / "export_presets.cfg").is_file()
            return await export(command, project, env, log)
        return 0

    worker_socket.side_effect = simulate
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost", headers=bearer_for(1)
    ) as api:
        with monkeypatch.context() as patch:
            if reverse:
                # The control loses the HTTP hint, then loses its lease before settlement.
                patch.setattr(GenerationWorker, "run_once", AsyncMock())
            patch.setattr(httpx, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(respond)))
            start = await api.post(START, json={"text_description": case.text})
        assert start.status_code == 200 and prompts == [case.text]
        run = start.json()
        pid = run["project_id"]
        assert run["run_id"] == pid and run["estimated_time_seconds"] is None
        async with ownership_db() as db:
            job = await db.get(GenerationJob, pid)
            assert job.wizard["text_description"] == case.text
            assert job.wizard["game_ir"]["schema_version"] == 3
            if reverse:
                assert job.status == "queued" and (await db.get(ProjectTokenReservation, pid)).operation_id == pid
        worker = GenerationWorker(generation._run_and_settle)
        if reverse:
            with monkeypatch.context() as patch:
                patch.setattr(generation, "settle_run", AsyncMock(side_effect=asyncio.CancelledError))
                with pytest.raises(asyncio.CancelledError):
                    await worker.run_once()
            assert not paths.project_workspace(pid).exists()
            await expire(ownership_db, pid)
            restart(prepare_generation, monkeypatch, AsyncMock(side_effect=AssertionError("2D fallback")))
            assert await worker.run_once()
        assert not await worker.run_once(pid)
        assert set(worlds) == {pid}
        result = await status(api, pid)
        assert result["is_3d"]
        web = result["web_export"]
        assert web["run_id"] == pid
        graph.art_pipeline.generate_project_assets.assert_not_awaited()
        audio.assert_not_awaited()
        assert stages[:2] == ["import.log", "bot.log"]
        if problem not in (None, "mirror"):
            assert result["status"] == "failed" and "Playtest failed" in result["error_message"]
            assert web["status"] == "blocked" and web["job_id"] is None
            assert len(stages) == 2 and not source_root(pid).exists()
            await unavailable(api, pid)
            assert (await api.post(EXPORT + "/request", json={"project_id": pid, "platform": "web"})).status_code == 409
            async with ownership_db() as db:
                assert await db.get(ProjectTokenReservation, pid) is None
                assert not await db.scalar(select(TokenLedger).where(TokenLedger.project_id == pid))
            return
        assert stages == ["import.log", "bot.log", "import.log", "export.log"], result
        await assert_finished(ownership_db, pid, pid, 2 if reverse else 1)
        assert set(result["result"]["stage_seconds"]) == {"queue", "setup", "integrate_godot", "playtest", "commit"}
        assert result["result"]["rooms_visited"] == [case.start, case.target, case.start]
        assert result["result"]["stability_score"] is None
        assert result["estimated_time_seconds"] == 0
        preview = f"{GEN}/{pid}/preview"
        meta = (await api.post(preview)).json()
        assert meta["web_export"] == web and f"/{web['job_id']}/" in meta["preview_url"]
        url = f"{GEN}/{pid}/download"
        bundle = (await api.get(url)).content
        assert hashlib.sha256(bundle).digest() == hashlib.sha256((await api.get(url)).content).digest()
        with ZipFile(BytesIO(bundle)) as archive:
            assert archive.read(f"{pid}_web.pck") == b"GDPC"
        for other in (2, 3):
            assert (await api.post(preview, headers=bearer_for(other))).status_code == 404
            assert (await api.get(url, headers=bearer_for(other))).status_code == 404
        assert (await api.post(f"{GEN}/{pid}/edit", json=WIZARD)).status_code == 409
        assert (await status(api, pid))["web_export"] == web
