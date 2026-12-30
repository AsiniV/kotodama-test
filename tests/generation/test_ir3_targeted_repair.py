"""H45. Damage the private builder output, never the independent H10 oracle or published source."""

import asyncio
import json
import shutil
from functools import partial
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest

from backend.api import generation
from backend.core import paths
from backend.core.config import get_settings
from backend.main import app
from backend.schemas.agent_schemas import GamePlan3D
from backend.schemas.api_schemas import PlannedGame3D
from backend.services import godot_v3, llm_client, orchestration
from backend.services.billing_service import BillingService
from backend.services.generation_worker import GenerationWorker
from backend.services.godot_v3 import module_edit
from backend.services.godot_v3 import targeted_repair as repair
from backend.services.godot_v3.route import REPORT
from backend.services.ir3_planner import assemble_game_ir_v3
from backend.services.web_build import source_root
from tests.generation import ir3_module_edit_live as floor
from tests.generation import ir3_web_live as web
from tests.generation import test_durable_generation as durable
from tests.generation import test_ir3_model_pipeline as models
from tests.generation import test_ir3_module_rollback as rollback
from tests.generation.test_ir3_module_edit import BODY
from tests.generation.test_ir3_planner import proposal

host = rollback.host
blender = models.blender
MARKER = '[node name="Entity_m5_floor_arrival" type="Marker3D" parent="."]\nposition = Vector3('


def break_link(project, index=0):
    path = project / module_edit.REGISTRY
    registry = json.loads(path.read_bytes())
    registry["routes"][index]["edge"]["entry"] = "absent"
    path.write_text(json.dumps(registry, sort_keys=True))


def block_entry(project):
    path = project / module_edit.HALL_SCENE
    source = path.read_text()
    assert source.count(MARKER + "0.0, 0.0, 0.0)") == 1
    path.write_text(source.replace(MARKER + "0.0, 0.0, 0.0)", MARKER + "50.0, 0.0, 0.0)"))


def block_trace(log):
    head, body = log.read_text().split(REPORT)
    trace = json.loads(body)
    sample = trace["samples"][-3]
    sample.update(zone="cafe", state_zone="cafe", events=[["zone", "cafe", "upper_hall", "floor"]])
    log.write_text(head + REPORT + json.dumps(trace) + "\n")


@pytest.mark.parametrize("case", [
    "link", "entry", "both", "repeated", "exhausted", "persistent", "unavailable",
    "injection", "foreign", "after_route",
])
async def test_edit_candidate(case, host, ownership_db, worker_socket, monkeypatch, tmp_path):
    api, pid, billing, stages, requests, save = host
    base = (await web.status(api, pid))["web_export"]
    project = paths.godot_project_path(pid)
    before = floor.hashes(project)
    funds = await billing.get_balance(1)
    install, simulate = orchestration.install_floor, worker_socket.side_effect
    expected, inputs = [], []
    propose = repair.Repairs.propose

    def observe(self, request, *args):
        inputs.append(request)
        return propose(self, request, *args)

    def damage(candidate, *args):
        install(candidate, *args)
        expected.append(floor.hashes(candidate))
        if case in {"link", "both", "repeated", "exhausted", "injection", "foreign", "after_route"}:
            break_link(candidate)
        if case == "exhausted":
            break_link(candidate, 1)
        if case in {"entry", "both", "persistent", "exhausted"}:
            block_entry(candidate)

    async def transport(command, source, env, log):
        status = await simulate(command, source, env, log)
        if log.name == "bot.log":
            assert "absent" not in (source / module_edit.REGISTRY).read_text()
            if "50.0, 0.0, 0.0" in (source / module_edit.HALL_SCENE).read_text() or case == "persistent":
                block_trace(log)
        return status

    monkeypatch.setattr(orchestration, "install_floor", damage)
    monkeypatch.setattr(repair.Repairs, "propose", observe)
    monkeypatch.setattr(worker_socket, "side_effect", transport)
    if case == "unavailable":
        monkeypatch.setattr(get_settings(), "godot_worker_socket", str(tmp_path / "no-process.sock"))
    if case == "repeated":
        replace = repair._replace

        def relapse(candidate, *args):
            replace(candidate, *args)
            break_link(candidate)

        monkeypatch.setattr(repair, "_replace", relapse)
    if case == "foreign":
        monkeypatch.setattr(repair, "_transitions", lambda r: {
            "field": "entry_point_id", "target_id": "player", "value": "m5_floor_arrival",
        })
    if case == "injection":
        monkeypatch.setattr(repair, "_transitions", lambda r: {
            "field": "entry_point_id", "target_id": "player", "value": "player", "script": "../bad.gd",
        })
    if case == "after_route":
        snapshot = generation.snapshot_source

        def tamper(project_id, run_id, *, staging):
            snapshot(project_id, run_id, staging=staging)
            (staging / run_id / "scenes/zone_dungeon.tscn").write_text("wrong zone")

        monkeypatch.setattr(generation, "snapshot_source", tamper)
    response = await api.post(f"{web.GEN}/{pid}/edit", json=dict(BODY, save_copy=save))
    assert response.status_code == 200
    run = response.json()["run_id"]
    result = await web.status(api, pid)
    assert len(requests) == 2 and len(expected) == 1
    assert floor.hashes(source_root(pid) / pid) == before
    for request in inputs:
        assert request.api_version == "1.0" and request.game_ir == 3
        private = (save, "dungeon", "applied_operations", floor.PROMPT)
        assert all(text not in request.model_dump_json() for text in private)
        if request.code == "entry.floor":
            assert request.frame.startswith(b"\x89PNG") and request.target_id == "m5_floor_arrival"
        else:
            assert request.code == "refs.missing_entity" and request.fragment.entry_point_id == "absent"
    async with ownership_db() as db:
        ledger = await floor.debits(db, pid)
    if case in {"link", "entry", "both"}:
        assert result["web_export"]["status"] == "ready", result
        assert result["result"]["rooms_visited"] == ["cafe", "upper_hall", "cafe"]
        assert before.items() <= floor.hashes(project).items()
        assert floor.hashes(project) == expected[0] == floor.hashes(source_root(pid) / run)
        assert ledger == [[1, "generation", pid, -1], [1, "edit", run, -1]]
        assert await billing.get_balance(1) == dict(funds, edit=funds["edit"] - 1)
        assert len(inputs) == len(result["result"]["repairs"]) == (2 if case == "both" else 1)
        plays = 1 if case == "link" else 2
        assert [name for _, name in stages] == ["import.log", "bot.log"] * plays + ["import.log", "export.log"]
        if plays == 2:
            logs = project.parent / "playtests"
            assert '"floor"' in (logs / "run-floor/bot.log").read_text()
            assert (logs / "run-floor-attempt-2/bot.log").is_file()
        return
    assert result["status"] == "failed" and result["playable"] == base, result
    assert result["web_export"]["status"] == "blocked" and not (source_root(pid) / run).exists()
    assert ledger == [[1, "generation", pid, -1]] and await billing.get_balance(1) == funds
    assert floor.hashes(project) == before
    await rollback.playable(api, pid, base["job_id"])
    if case == "unavailable":
        assert "worker unavailable" in result["error_message"] and not inputs and not stages
    elif case == "persistent":
        assert len(inputs) == 1 and len(stages) == 4 and "rejected: floor" in result["error_message"]
    elif case == "repeated":
        assert not stages and "Unchanged 3D defect" in result["error_message"]
        assert len(result["result"]["repairs"]) == 1
    elif case == "exhausted":
        assert len(stages) == 2 and "repairs exhausted" in result["error_message"]
        assert len(result["result"]["repairs"]) == repair.LIMIT == 2
    elif case == "after_route":
        assert len(stages) == 2 and "STANDARD_ONLY" in result["error_message"] and "пересмотр" in result["error_message"]
    elif case == "foreign":
        assert not stages and "Out-of-scope" in result["error_message"]
    else:
        assert not stages and "script" in result["error_message"]


async def test_corrupt_model(ownership_db, bearer_for, prepare_generation, worker_socket, blender, monkeypatch):
    graph = prepare_generation()
    await BillingService().change_plan(1, "premium", "signup")
    client = llm_client.LLMClient(backend="openai", openai_base_url="http://provider/v1", openai_api_key="")
    monkeypatch.setattr(llm_client, "get_llm_client", AsyncMock(return_value=client))
    stages, calls, produced = [], [], []
    produce, export = godot_v3.produce_glb, worker_socket.side_effect

    def respond(request):
        calls.append(request)
        reply = json.dumps({"unsupported": [], "models": models.SPEC})
        return httpx.Response(200, json={"choices": [{"message": {"content": reply}}]})

    async def corrupt(project, recipe, **kwargs):
        bundle = await produce(project, recipe, **kwargs)
        produced.append(recipe.asset_id)
        if recipe.owner_id == "gift" and produced.count(recipe.asset_id) == 1:
            (bundle / "model.glb").write_bytes(b"corrupt")
        return bundle

    async def transport(command, source, env, log):
        stages.append(log.name)
        if log.name == "export.log":
            return await export(command, source, env, log)
        shutil.copyfile(models.EVIDENCE / log.name, log)
        if log.name == "bot.log":
            for png in models.EVIDENCE.glob("*.png"):
                shutil.copyfile(png, Path(command[-1]) / png.name)
        return 0

    monkeypatch.setattr(godot_v3, "produce_glb", corrupt)
    worker_socket.side_effect = transport
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost", headers=bearer_for(1)
    ) as api:
        monkeypatch.setattr(httpx, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(respond)))
        started = await api.post(web.START, json={"text_description": models.PROMPT})
        pid = started.json()["project_id"]
        result = await web.status(api, pid)
    assert result["web_export"]["status"] == "ready", result
    assert stages == ["import.log", "bot.log", "import.log", "export.log"]
    assert len(calls) == 1 and blender.await_count == 3  # Recovery is an H32 cache hit.
    assert produced == ["reward_model", "table_model", "tool_model", "reward_model"]
    assert result["result"]["repairs"][0].startswith("asset.corrupt_glb reward_model -> models ")
    graph.art_pipeline.generate_project_assets.assert_not_awaited()
    async with ownership_db() as db:
        assert await floor.debits(db, pid) == [[1, "generation", pid, -1]]


async def test_resume_rechecks_patch_without_another_repair(host, ownership_db, prepare_generation, monkeypatch):
    api, pid, _, stages, requests, save = host
    install = orchestration.install_floor
    before = floor.hashes(paths.godot_project_path(pid))
    calls = []

    def damaged(candidate, *args):
        install(candidate, *args)
        break_link(candidate)
        calls.append(candidate)

    with monkeypatch.context() as patch:
        patch.setattr(GenerationWorker, "run_once", AsyncMock())
        response = await api.post(f"{web.GEN}/{pid}/edit", json=dict(BODY, save_copy=save))
    run = response.json()["run_id"]
    worker = GenerationWorker(generation._run_and_settle)
    monkeypatch.setattr(orchestration, "install_floor", damaged)
    with monkeypatch.context() as patch:
        patch.setattr(orchestration, "play_round_trip", AsyncMock(side_effect=asyncio.CancelledError))
        with pytest.raises(asyncio.CancelledError):
            await worker.run_once(run)
    assert not stages and floor.hashes(paths.godot_project_path(pid)) == before
    durable.restart(prepare_generation, monkeypatch, AsyncMock(side_effect=AssertionError("2D fallback")))
    await durable.expire(ownership_db, run)
    assert await worker.run_once(run)
    result = await web.status(api, pid)
    assert result["web_export"]["status"] == "ready", result
    assert len(requests) == 2 and len(calls) == len(result["result"]["repairs"]) == 1
    assert [name for _, name in stages] == ["import.log", "bot.log", "import.log", "export.log"]
    async with ownership_db() as db:
        assert await floor.debits(db, pid) == [[1, "generation", pid, -1], [1, "edit", run, -1]]


@pytest.mark.parametrize("case", ["missing", "ambiguous", "locked"])
def test_new_game_route_contract(case, tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")
    plan = GamePlan3D.model_validate(proposal()["plan"])
    ir = assemble_game_ir_v3(plan)
    planned = PlannedGame3D(text_description="3D museum", plan=plan, game_ir=ir)
    project = godot_v3.build_candidate("museum", ir, workspace_path=tmp_path)
    expected = floor.hashes(project)
    modes = project / "data/modes_3d.json"
    data = json.loads(modes.read_bytes())
    edge = ir.mode_graph.transitions[0]
    binding = data["routes"][edge.source.zone_id][edge.source.mode_id][edge.trigger_id]
    if case == "missing":
        del binding["entry"]
    elif case == "ambiguous":
        binding["entry"] = next(e.entity_id for e in ir.entities if e.zone_id == edge.target.zone_id
                                and e.entity_id != edge.entry_point_id)
    else:
        binding["condition"] = False
    modes.write_text(json.dumps(data, sort_keys=True))
    damaged = floor.hashes(project)
    repairs = repair.Repairs([], 0)
    if case == "missing":
        assert repair.check_routes(project, planned, None, repairs)
        assert not repair.check_routes(project, planned, None, repairs)
        assert repairs.history[0].startswith(f"transitions.missing_entry {edge.trigger_id} -> transitions")
        assert expected == floor.hashes(project)
    else:
        with pytest.raises(ValueError):
            repair.check_routes(project, planned, None, repairs)
        assert not repairs.history and damaged == floor.hashes(project)
