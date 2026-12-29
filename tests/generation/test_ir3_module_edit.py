"""H40 offline. The real edit endpoint, reservations, graph, worker protocol and Web export."""

import asyncio
import hashlib
import json
import shutil
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest

from backend.api import generation
from backend.core import paths
from backend.main import app
from backend.models.schemas import GenerationJob
from backend.schemas.agent_schemas import ModelSet3D
from backend.services import godot_v3, llm_client, model_set, orchestration
from backend.services.billing_service import BillingService
from backend.services.generation_worker import GenerationWorker
from backend.services.godot_v3 import floor_route, module_edit
from backend.services.godot_v3.route import DRIVER, REPORT, read_trace
from backend.services.ir3_planner import assemble_game_ir_v3
from tests.generation import ir3_module_edit_live as live
from tests.generation import ir3_web_live as web
from tests.generation import test_durable_generation as durable
from tests.generation import test_ir3_hybrid_loop as h27
from tests.generation import test_ir3_model_pipeline as h31

blender = h31.blender
EVIDENCE = paths.REPO_ROOT / "tests/live/artifacts/h40/worker"
BODY = {"text_description": live.PROMPT}
DELTA = {
    "api_version": "1.0",
    "module_id": "floor",
    "attach_to": "cafe",
    "room": "upper_hall",
    "stairs": "two_way",
    "tables": 2,
}


@asynccontextmanager
async def edit_host(case, ownership_db, bearer_for, prepare_generation, worker_socket, monkeypatch):
    graph = prepare_generation()
    billing = BillingService()
    await billing.change_plan(1, "premium", "signup")
    client = llm_client.LLMClient(backend="openai", openai_base_url="http://provider/v1", openai_api_key="")
    monkeypatch.setattr(llm_client, "get_llm_client", AsyncMock(return_value=client))
    stages, requests = [], []
    export = worker_socket.side_effect

    def respond(request):
        messages = json.loads(request.content)["messages"]
        requests.append(messages)
        if len(requests) == 1:
            reply = {"unsupported": [], "hybrid_loop": h27.terms(live.CASE).model_dump()}
        elif callable(case):
            reply = {"addition": case(messages)}
        else:
            delta = {
                "foreign_zone": dict(DELTA, attach_to="dungeon"),
                "script": dict(DELTA, script="evil.gd"),
                "unsupported": None,
            }.get(case, DELTA)
            reply = {"addition": delta}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(reply)}}]})

    async def simulate(command, project, env, log):
        edited = (project / "data/extensions_3d.json").exists()
        stages.append((edited, log.name))
        bot = project / "scripts/bot_player/bot_player.gd"
        if log.name == "export.log":
            assert not bot.exists()
            status = await export(command, project, env, log)
            if edited:
                entry = Path(command[-1])
                sizes = {p.name: p.stat().st_size for p in (entry.with_suffix(".pck"), entry.with_suffix(".wasm"))}
                config = json.dumps({"executable": entry.stem, "fileSizes": sizes})
                entry.with_suffix(".js").write_bytes(
                    b"if (typeof window !== 'undefined') {\n\twindow['Engine'] = Engine;\n}\n"
                )
                entry.write_text(
                    f'<html><script src="{entry.stem}.js"></script><script>window.KotodamaSave = {{}};\n'
                    f"const GODOT_CONFIG = {config};</script></html>"
                )
            return status
        evidence = EVIDENCE if edited else h27.EVIDENCE / "lighthouse/worker"
        shutil.copyfile(evidence / log.name, log)
        if log.name == "bot.log":
            assert bot.read_bytes() == DRIVER.read_bytes()
            if edited:
                source = (project / "h19-copy.txt").read_bytes()
                revision = json.loads((project / module_edit.REGISTRY).read_bytes())["save_revision"]
                line = f"Migration3D:ok {revision} {hashlib.sha256(source).hexdigest()}"
                log.write_text(line + "\n" + log.read_text())
                head, raw = log.read_text().split(REPORT)
                trace = json.loads(raw)
                if case == "no_return":
                    trace["samples"][-1]["events"] = []
                    log.write_text(head + REPORT + json.dumps(trace) + "\n")
            for png in evidence.glob("*.png"):
                shutil.copyfile(png, Path(command[-1]) / png.name)
        return 0

    worker_socket.side_effect = simulate
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost", headers=bearer_for(1)
    ) as api:
        monkeypatch.setattr(httpx, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(respond)))
        start = await api.post(web.START, json={"text_description": live.CASE["text"]})
        assert start.status_code == 200, start.text
        pid = start.json()["project_id"]
        await web.assert_finished(ownership_db, pid, pid, 1)
        stages.clear()
        yield api, pid, graph, billing, stages, requests


@pytest.mark.parametrize("case", ["success", "resume", "foreign_zone", "script", "unsupported", "no_return"])
async def test_edit_http(case, ownership_db, bearer_for, prepare_generation, worker_socket, monkeypatch):
    async with edit_host(case, ownership_db, bearer_for, prepare_generation, worker_socket, monkeypatch) as host:
        api, pid, graph, billing, stages, requests = host
        project = paths.godot_project_path(pid)
        url = f"{web.GEN}/{pid}/edit"
        initial = await web.status(api, pid)
        before = live.hashes(project)
        funds = await billing.get_balance(1)
        for other in (2, 3):
            assert (await api.post(url, headers=bearer_for(other), json=BODY)).status_code == 404
        assert (await api.post(url, json=dict(BODY, extension=DELTA))).status_code == 422
        assert (await api.post(url, json={"text_description": " "})).status_code == 422
        assert len(requests) == 1
        monkeypatch.setattr(orchestration, "integrate_godot_project", lambda *a, **k: pytest.fail("Full rebuild"))
        monkeypatch.setattr(orchestration, "build_model_candidate", AsyncMock(side_effect=AssertionError("Model pass")))
        if case == "resume":
            with monkeypatch.context() as patch:
                patch.setattr(GenerationWorker, "run_once", AsyncMock())
                response = await api.post(url, json=BODY)
            run = response.json()["run_id"]
            worker = GenerationWorker(generation._run_and_settle)
            with monkeypatch.context() as patch:
                patch.setattr(generation, "settle_run", AsyncMock(side_effect=asyncio.CancelledError))
                with pytest.raises(asyncio.CancelledError):
                    await worker.run_once(run)
            assert live.hashes(project) == before
            await durable.expire(ownership_db, run)
            durable.restart(prepare_generation, monkeypatch, AsyncMock(side_effect=AssertionError("2D fallback")))
            assert await worker.run_once(run)
            assert not await worker.run_once(run)
        else:
            response = await api.post(url, json=BODY)
        assert requests[1][-1]["content"] == live.PROMPT
        system = requests[1][0]["content"]
        assert all(word in system for word in ("attachment", "cafe", "1.0", "Mira", "coins", "workbench"))
        assert live.CASE["text"] not in system and "progression_check" not in system
        result = await web.status(api, pid)
        after = live.hashes(project)
        wallet = await billing.get_balance(1)
        graph.art_pipeline.generate_project_assets.assert_not_awaited()
        orchestration.build_model_candidate.assert_not_awaited()
        async with ownership_db() as db:
            ledger = await live.debits(db, pid)
            if case not in ("success", "resume"):
                assert before == after and wallet == funds and ledger == [[1, "generation", pid, -1]]
                if case == "no_return":
                    assert response.status_code == 200 and result["web_export"]["status"] == "blocked"
                    assert "Failed staircase" in result["error_message"]
                    assert stages == [(True, "import.log"), (True, "bot.log")]
                else:
                    assert response.status_code == (422 if case == "unsupported" else 502), response.text
                    assert not stages and result["web_export"] == initial["web_export"]
                return
            assert response.status_code == 200, response.text
            run = response.json()["run_id"]
            assert run != pid and result["is_3d"] and result["web_export"]["status"] == "ready", result
            assert result["web_export"]["job_id"] != initial["web_export"]["job_id"]
            assert result["result"]["rooms_visited"] == ["cafe", "upper_hall", "cafe"]
            assert ledger == [[1, "generation", pid, -1], [1, "edit", run, -1]]
            assert wallet == dict(funds, edit=funds["edit"] - 1)
            job = await db.get(GenerationJob, run)
            assert job.attempts == (2 if case == "resume" else 1)
            assert job.wizard["extension"] == DELTA and job.wizard["text_description"] == live.PROMPT
            assert job.wizard["game_ir"] == (await db.get(GenerationJob, pid)).wizard["game_ir"]
        assert before.items() <= after.items()
        assert after.keys() - before.keys() == {
            "data/modules/floor/manifest.json",
            "data/extensions_3d.json",
            "scenes/floor_landing.tscn",
            "scenes/zone_upper_hall.tscn",
        }
        # On takeover the graph resumes after acceptance. Export is private to each lease.
        exports = ["import.log", "export.log"] * (2 if case == "resume" else 1)
        assert stages == [(True, stage) for stage in ["import.log", "bot.log", *exports]]
        assert (await api.post(f"{web.GEN}/{pid}/preview")).status_code == 200
        assert (await api.get(f"{web.GEN}/{pid}/download?format=web")).status_code == 200
        assert (await api.post(url, json=BODY)).status_code == 409
        assert len(requests) == 2


@pytest.mark.parametrize(
    "change",
    [
        {"module_id": "../core"},
        {"api_version": "2.0"},
        {"stairs": "one_way"},
        {"room": "dungeon"},
        {"attach_to": "shop"},
        {"tables": True},
        {"tables": 4096},
        {"path": "res://script.gd"},
        {"requires": {"other": "1.0.0"}},
        {"coins": 100},
        {"player_id": "other"},
    ],
)
def test_closed_delta(change):
    ir = assemble_game_ir_v3(h27.expand_hybrid(h27.terms(live.CASE)))
    with pytest.raises(ValueError):
        module_edit.compose(ir, module_edit.FloorAddition.model_validate({**DELTA, **change}))


def test_pre_registry_project(tmp_path):
    plan = h27.expand_hybrid(h27.terms(live.CASE))
    ir = assemble_game_ir_v3(plan)
    project = godot_v3.build_candidate("old", ir, workspace_path=tmp_path)
    runtime = project / "scripts/modules"
    (runtime / "extension_registry.gd").unlink()
    adapters = ("game_mode_manager", "world_state", "room_3d", "zone_candidate", "navigation_3d")
    for name in adapters:
        (runtime / f"{name}.gd").write_text("# previous adapter")
    before = live.hashes(project)
    edit = module_edit.FloorEdit(
        **BODY,
        plan=plan,
        game_ir=ir,
        base_run_id="old",
        base_sha256=module_edit.fingerprint(project, "old", ir),
        extension=module_edit.FloorAddition(**DELTA),
    )
    module_edit.install(project, "old", edit)
    godot_v3.check_module_snapshot(project)
    after = live.hashes(project)
    assert {key for key, digest in before.items() if after.get(key) != digest} == {
        f"scripts/modules/{name}.gd" for name in adapters
    }
    for name in (*adapters, "extension_registry"):
        filename = f"{name}.gd"
        assert (runtime / filename).read_bytes() == Path(godot_v3.__file__).with_name(filename).read_bytes()


def test_occupied_zone():
    plan = model_set.expand(ModelSet3D.model_validate({**h31.SPEC, "room": "upper_hall"}))
    ir = assemble_game_ir_v3(plan)
    with pytest.raises(ValueError, match="Occupied extension zone"):
        module_edit.compose(ir, module_edit.FloorAddition(**dict(DELTA, attach_to="upper_hall")))


@pytest.mark.parametrize("case", ["valid", "stale", "tampered", "bad_glb"])
async def test_reuse_models_without_blender_pass(blender, tmp_path, case):
    plan = model_set.expand(ModelSet3D.model_validate(h31.SPEC))
    host = assemble_game_ir_v3(plan)
    project = await godot_v3.build_model_candidate("old", host, workspace_path=tmp_path)
    edit = module_edit.FloorEdit(
        **BODY,
        plan=plan,
        game_ir=host,
        base_run_id="old",
        base_sha256=module_edit.fingerprint(project, "old", host),
        extension=module_edit.FloorAddition(**dict(DELTA, attach_to="loft", tables=4)),
    )
    before = live.hashes(project)
    blender.reset_mock()
    if case == "stale":
        (project / godot_v3.MAIN_SCENE).write_text("changed")
        with pytest.raises(ValueError, match="source changed"):
            module_edit.install(project, "old", edit)
        assert not (project / module_edit.REGISTRY).exists()
        return
    if case == "bad_glb":
        next(project.rglob("*.glb")).write_bytes(b"broken")
        with pytest.raises(ValueError, match="required GLB"):
            module_edit.install(project, "old", edit)
        return
    module_edit.install(project, "old", edit)
    blender.assert_not_awaited()
    assert before.items() <= live.hashes(project).items()
    godot_v3.check_required_models(project, host)
    godot_v3.check_module_snapshot(project)
    assert (project / "scenes/zone_loft.tscn").read_text().count(".glb") == 3
    if case == "tampered":
        path = project / module_edit.REGISTRY
        changed = json.loads(path.read_bytes())
        changed["routes"][1]["edge"]["zone"] = "elsewhere"
        path.write_text(json.dumps(changed))
        with pytest.raises(ValueError, match="registry"):
            godot_v3.check_module_snapshot(project)


@pytest.mark.parametrize("issue", ["actor", "balance", "contact", "zone", "arrival"])
def test_worker_rejects_bad_observations(issue):
    plan = h27.expand_hybrid(h27.terms(live.CASE))
    trace = read_trace(EVIDENCE, floor_route.inputs(plan))
    floor_route.verify(plan, trace)
    samples = trace.samples
    if issue == "actor":
        samples[-1].actor = "other"
    elif issue == "balance":
        samples[-3].inventory["coins"] = 20
    elif issue == "contact":
        samples[-2].areas.clear()
    elif issue == "zone":
        samples[-3].state_zone = "cafe"
    else:
        samples[-1].position = (9, 0, 0)
    with pytest.raises(ValueError):
        floor_route.verify(plan, trace)
