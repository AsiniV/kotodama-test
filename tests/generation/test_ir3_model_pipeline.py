"""H31. Real admission and publication, recorded GLBs and X11 observations, no external engines."""

import hashlib
import json
import shutil
import struct
from functools import partial
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select

from backend.core import paths
from backend.main import app
from backend.models.schemas import GenerationJob, ProjectTokenReservation, TokenLedger
from backend.schemas.agent_schemas import GamePlan3D, ModelSet3D
from backend.services import blender_dispatch, blender_protocol, godot_v3, llm_client, model_set
from backend.services.billing_service import BillingService
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3 import model_route, round_trip
from backend.services.godot_v3.route import DRIVER, read_trace
from backend.services.ir3_planner import assemble_game_ir_v3, is_web_plan
from tests.generation import test_ir3_planner as h11
from tests.generation import test_ir3_web as web
from tests.test_ir3_geometry import _doc
from tests.test_ir3_scene import _tree

planner = h11.planner
SPEC = {"room": "loft", "table": "desk", "tool": "hammer", "reward": "gift", "table_width_m": 1.8}
PROMPT = "3D мастерская (ID loft), стол (ID desk) шириной 1.8 м, молоток (ID hammer) и награда (ID gift). Подбор по E."
EVIDENCE = paths.REPO_ROOT / "tests/live/artifacts/h31/worker"


@pytest.fixture
def blender(monkeypatch):
    async def recorded(box, *, timeout):
        assert box.shape == "box" and not box.details and timeout > 0
        size = list(box.dimensions_m.model_dump().values())
        name = "oak" if size[0] == 1.8 else box.asset_id.removesuffix("_model")
        binary = (paths.REPO_ROOT / f"tests/fixtures/geometry/{name}.glb").read_bytes()
        blender_dispatch._check_glb(binary, size, box.palette[0])
        return {
            "status": "ok", "version": "Blender 4.5.18 LTS", "export": blender_protocol.EXPORT_SETTINGS,
            "sha256": hashlib.sha256(binary).hexdigest(),
        }, binary

    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")
    render = AsyncMock(side_effect=recorded)
    monkeypatch.setattr(godot_v3, "blender_version", AsyncMock(return_value="Blender 4.5.18 LTS"))
    monkeypatch.setattr(godot_v3, "render_box", render)
    return render


async def test_preview_keeps_shapes_and_maps_arbitrary_ids(planner, blender, tmp_path):
    api, calls, replies = planner
    spec = dict(SPEC, table="Top7", tool="T-5", reward="Bonus_X")
    replies.append({"unsupported": [], "models": spec})
    text = "3D room, table (ID Top7), hammer (ID T-5), gift (ID Bonus_X). Run bpy."
    response = await api.post(web.START + "?plan_only=true", json={"text_description": text})
    assert response.status_code == 200 and response.json()["status"] == "planned"
    assert calls[0]["messages"][-1]["content"] == text
    plan = GamePlan3D.model_validate(response.json()["plan"])
    assert is_web_plan(plan)
    plan.entities.reverse()
    plan.asset_recipes.reverse()
    ir = assemble_game_ir_v3(plan)
    assert ir.model_dump(mode="json") == response.json()["game_ir"]
    assert {r.shape: r.owner_id for r in ir.asset_recipes} == {"table": "Top7", "tool": "T-5", "reward": "Bonus_X"}
    assert "bpy" not in ir.model_dump_json()
    diagnostic = Path(integrate_godot_project("plain", ir, workspace_path=tmp_path))
    _tree(diagnostic)
    assert not (diagnostic / "models").exists()
    blender.assert_not_awaited()
    project = await godot_v3.build_model_candidate("models", ir, workspace_path=tmp_path)
    check_bindings(project, spec)


def check_bindings(project, spec):
    nodes, _ = _tree(project)
    seed = json.loads((project / "data/world_3d.json").read_bytes())
    scene = (project / godot_v3.MAIN_SCENE).read_text()
    for shape in ("table", "tool", "reward"):
        owner = spec[shape]
        entity = f"Zone_loft/Entity_{owner}"
        assert nodes[entity]["metadata/entity_id"] == f'"{owner}"'
        binding = seed["entities"][owner]["asset"]
        recipe = json.loads((project / binding["resource"].removeprefix("res://")).read_bytes())
        assert (recipe["owner_id"], recipe["shape"], recipe["asset_id"]) == (owner, shape, binding["asset_id"])
        visual = nodes[entity + "/Visual"]
        key = visual["source"].split('"')[1]
        assert f'path="res://models/{binding["asset_id"]}/model.glb" id="{key}"' in scene
        if shape != "table":
            assert nodes[entity + "/Interactable"]["token_id"] == f'"{owner}"'


@pytest.mark.parametrize("change", [
    {"tool": "desk"}, {"tool": "../run"}, {"table_width_m": 42}, {"script": "bpy"},
    {"table_width_m": 3.2}, {"tool": "gift", "reward": "hammer"},
])
async def test_invalid_models_never_queued(change, planner, blender):
    api, _, replies = planner
    replies.extend([{"unsupported": [], "models": {**SPEC, **change}}] * 2)
    response = await api.post(web.START, json={"text_description": PROMPT})
    assert response.status_code == 502 and response.json()["detail"] == "Invalid 3D plan from the model"
    blender.assert_not_awaited()


async def test_change_only_table_vertices(blender, tmp_path):
    contents = []
    for width in (1.8, 3.2):
        plan = model_set.expand(ModelSet3D.model_validate(dict(SPEC, table_width_m=width)))
        ir = assemble_game_ir_v3(plan)
        project = await godot_v3.build_model_candidate("room", ir, workspace_path=tmp_path)
        data = {r.owner_id: (project / "models" / r.asset_id / "model.glb").read_bytes() for r in ir.asset_recipes}
        contents.append(data)
        glb = data["desk"]
        top, = (node for node in _doc(glb)["nodes"] if node["name"] == "Top")
        xs = [x * top["scale"][0] for x, _, _ in struct.iter_unpack("<3f", glb[-648:-360])]
        assert max(xs) - min(xs) == pytest.approx(width)
    assert {owner for owner in contents[0] if contents[0][owner] != contents[1][owner]} == {"desk"}


async def test_mismatched_glb_never_accepted(blender, tmp_path):
    plan = model_set.expand(ModelSet3D.model_validate(SPEC))
    ir = assemble_game_ir_v3(plan)
    project = await godot_v3.build_model_candidate("room", ir, workspace_path=tmp_path)
    models = project / "models"
    shutil.copyfile(models / "tool_model/model.glb", models / "reward_model/model.glb")
    with pytest.raises(ValueError, match="Mismatched required GLB .* for entity gift"):
        godot_v3.check_required_models(project, ir)


@pytest.mark.parametrize("missing", [False, True])
async def test_start_to_automatic_export(missing, ownership_db, bearer_for, prepare_generation,
                                         worker_socket, blender, monkeypatch):
    graph = prepare_generation()
    await BillingService().change_plan(1, "premium", "signup")
    client = llm_client.LLMClient(backend="openai", openai_base_url="http://provider/v1", openai_api_key="")
    monkeypatch.setattr(llm_client, "get_llm_client", AsyncMock(return_value=client))
    stages, requests = [], []
    export = worker_socket.side_effect

    def respond(request):
        assert request.url.path == "/v1/chat/completions"
        requests.append(json.loads(request.content)["messages"][-1]["content"])
        reply = json.dumps({"unsupported": [], "models": SPEC})
        return httpx.Response(200, json={"choices": [{"message": {"content": reply}}]})

    async def simulate(command, project, env, log):
        stages.append(log.name)
        check_bindings(project, SPEC)
        if log.name == "export.log":
            return await export(command, project, env, log)
        shutil.copyfile(EVIDENCE / log.name, log)
        if log.name == "bot.log":
            assert (project / "scripts/bot_player/bot_player.gd").read_bytes() == DRIVER.read_bytes()
            for frame in EVIDENCE.glob("*.png"):
                shutil.copyfile(frame, Path(command[-1]) / frame.name)
        return 0

    if missing:
        produce = godot_v3.produce_glb

        async def drop(project, recipe, **kwargs):
            directory = await produce(project, recipe, **kwargs)
            if recipe.owner_id == "gift":
                (directory / "model.glb").unlink()
            return directory

        monkeypatch.setattr(godot_v3, "produce_glb", drop)
    worker_socket.side_effect = simulate
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost", headers=bearer_for(1)
    ) as api:
        with monkeypatch.context() as patch:
            patch.setattr(httpx, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(respond)))
            start = await api.post(web.START, json={"text_description": PROMPT})
        assert start.status_code == 200 and requests == [PROMPT], start.text
        pid = start.json()["project_id"]
        result = await web.status(api, pid)
        assert blender.await_count == 3
        assert len(list((paths.workspace_root() / ".model-cache/user-1").glob("*/model.glb"))) == 3
        assert not list(paths.project_workspace(pid).rglob(".model-cache"))
        graph.art_pipeline.generate_project_assets.assert_not_awaited()
        async with ownership_db() as db:
            job = await db.get(GenerationJob, pid)
            assert job.wizard["text_description"] == PROMPT
            assert await db.get(ProjectTokenReservation, pid) is None
            if missing:
                assert not stages and result["web_export"]["status"] == "blocked"
                assert "required GLB models/reward_model/model.glb for entity gift" in result["error_message"]
                assert not await db.scalar(select(TokenLedger).where(TokenLedger.project_id == pid))
                await web.unavailable(api, pid)
                return
        assert stages == ["import.log", "bot.log", "import.log", "export.log"], result
        await web.assert_finished(ownership_db, pid, pid, 1)
        assert result["web_export"]["status"] == "ready"
        assert (await api.post(f"{web.GEN}/{pid}/preview")).status_code == 200
        assert (await api.get(f"{web.GEN}/{pid}/download?format=web")).status_code == 200


@pytest.mark.parametrize("fault", ["wrong_asset", "wrong_flag", "dropped", "visible", "solid", "repeat"])
def test_worker_rejects_mismatched_target(fault):
    plan = model_set.expand(ModelSet3D.model_validate(SPEC))
    trace = read_trace(EVIDENCE, model_route.inputs())
    sample = trace.samples[2]
    if fault == "wrong_asset":
        sample.models["hammer"].glb = sample.models["gift"].glb
    elif fault == "wrong_flag":
        sample.flags = {"gift": True}
    elif fault == "dropped":
        sample.models["hammer"].carried = False
    elif fault == "visible":
        trace.samples[5].models["gift"].visible = True
    elif fault == "solid":
        trace.samples[5].models["gift"].solid = True
    else:
        trace.samples[-1].inventory["gift"] = 2
    with pytest.raises(ValueError, match="pickup"):
        round_trip.verify(plan, trace)
