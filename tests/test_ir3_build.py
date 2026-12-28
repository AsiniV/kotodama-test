"""H24 offline. Production prompt and project entry points, local model and worker transports."""

import json
from pathlib import Path

import pytest

from backend.core import paths
from backend.schemas.agent_schemas import GamePlan3D, parse_game_ir
from backend.services.godot_integrator import integrate_godot_project
from backend.services.ir3_planner import assemble_game_ir_v3, is_web_plan
from backend.services.ir_validator import validate_game_ir
from tests.generation import test_ir3_planner as h11
from tests.live import ir3_build as live
from tests.test_ir3_scene import _tree

planner = h11.planner
EVIDENCE = Path(__file__).parent / "live/artifacts/h24"
START = "/api/v1/generation/start-prompt"


@pytest.fixture(autouse=True)
def core(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")


@pytest.fixture
def plan():
    return json.loads(live.FIXTURE.read_bytes())


async def test_prompt_to_workshop(planner, plan, tmp_path):
    api, calls, replies = planner
    text = "3D песочница. В мастерской (ID workshop) ставь верстаки по 5 монет. Начни с 10. Есть выход во двор."
    replies.append({"unsupported": [], "plan": plan})
    response = await api.post(START, json={"text_description": text})
    assert response.status_code == 200 and response.json()["status"] == "planned"
    (request,) = calls
    system, user = request["messages"]
    assert user["content"] == text and '"object_id":"workbench"' in system["content"]
    assert "Build3D" in json.dumps(request["response_format"]["json_schema"])
    compiled = GamePlan3D.model_validate(response.json()["plan"])
    assert compiled == GamePlan3D.model_validate(plan) and not is_web_plan(compiled)
    ir = parse_game_ir(response.json()["game_ir"])
    plan["entities"].reverse()
    assert ir == assemble_game_ir_v3(GamePlan3D.model_validate(plan))
    project = Path(integrate_godot_project("test", ir.model_dump_json(), workspace_path=tmp_path))
    modes = json.loads((project / "data/modes_3d.json").read_bytes())
    assert modes["start"] == "walk"
    assert modes["modes"]["sandbox"] == {
        "mode_id": "sandbox", "camera": "rts", "controls": "pointer", "ui": "map",
        "allowed_actions": ["build", "interact"],
    }
    for source, target in (("walk", "sandbox"), ("sandbox", "walk")):
        assert modes["routes"]["workshop"][source]["sandbox_switch_0"] == {
            "target": target, "action": "interact", "condition": True,
        }
    assert "sandbox" not in modes["routes"]["yard"]
    seed = json.loads((project / "data/world_3d.json").read_bytes())
    assert seed["build"] == {
        "object_id": "workbench", "price": {"coins": 5}, "zone_id": "workshop", "half_extent": [5, 4],
    }
    assert seed["entities"]["player"]["inventory"] == {"coins": 10}
    assert "workbench" not in seed["entities"]
    nodes, _ = _tree(project)
    assert nodes["HUD/Selection"]["script"] == 'ExtResource("Build")'
    assert nodes["HUD/Build"]["visible"] == "false" and "HUD/Inventory" in nodes
    assert nodes["Zone_workshop/Entity_sandbox_switch_0"]["type"] == "Area3D"
    assert "HUD/GroupOrder" not in nodes
    for name in ("build_3d.gd", "rts_selection.gd", "world_state.gd"):
        assert (project / "scripts/modules" / name).read_bytes() == (
            paths.REPO_ROOT / "backend/services/godot_v3" / name
        ).read_bytes()


@pytest.mark.parametrize("bad", [
    {"object_id": "res://custom.gd"}, {"object_id": "turret"}, {"script": "custom"},
    {"instance_id": "taken"}, {"position": [1, 2, 3]}, {"price": {"resource_id": "coins", "quantity": 0}},
])
async def test_reject_out_of_catalog_before_admission(planner, plan, bad):
    api, calls, replies = planner
    plan["build"].update(bad)
    replies.extend([{"unsupported": [], "plan": plan}] * 2)
    result = await api.post(START, json={"text_description": "3D: установить верстак по сетке"})
    assert result.status_code == 502 and len(calls) == 2


@pytest.mark.parametrize(("path", "bad", "code"), [
    (("build",), None, "build.binding"),
    (("ledger",), None, "build.binding"),
    (("mode_graph",), None, "build.binding"),
    (("mode_graph", "modes", 1, "allowed_actions"), ["interact", "select", "build"], "build.mode"),
    (("mode_graph", "modes", 1, "controls"), "character", "build.mode"),
    (("mode_graph", "modes", 1, "camera"), "overhead", "build.mode"),
    (("mode_graph", "transitions", -1, "condition"), {"flag": "missing"}, "build.switch"),
    (("entities", -1, "components", "body"), "static", "transitions.conflicting_body"),
    (("ledger", "resources", 0, "kind"), "item", "ledger.resource_kind"),
    (("build", "price", "resource_id"), "generation", "ledger.unknown_resource"),
    (("build", "price", "quantity"), -1, "schema.invalid"),
    (("build", "price", "quantity"), True, "schema.invalid"),
    (("build", "price", "quantity"), 1.5, "schema.invalid"),
    (("build", "price", "quantity"), 2**31, "schema.invalid"),
    (("zones", 0, "transform", "rotation_degrees", "x"), 1, "build.transform"),
    (("zones", 0, "transform", "scale", "z"), 0.1, "build.transform"),
    (("zones", 0, "room", "width"), 1, "build.room"),
])
def test_bad_world_fails_before_build(plan, tmp_path, path, bad, code):
    ir = assemble_game_ir_v3(GamePlan3D.model_validate(plan)).model_dump()
    target = ir
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = bad
    assert code in validate_game_ir(ir).error_codes
    with pytest.raises(ValueError):
        integrate_godot_project("bad", ir, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())


def test_unfunded_plan_and_rotated_room(plan, tmp_path):
    plan["ledger"]["initial"] = []
    plan["entities"][0]["entity_id"] = "sandbox_switch_0"
    ir = assemble_game_ir_v3(GamePlan3D.model_validate(plan))
    ir.zones[0].transform.rotation_degrees.y = 22
    ir.zones[0].room.depth = 11
    project = Path(integrate_godot_project("zero", ir, workspace_path=tmp_path))
    seed = json.loads((project / "data/world_3d.json").read_bytes())
    assert "inventory" not in seed["entities"]["player"]
    assert seed["build"]["half_extent"] == [5, 5.5]
    assert "sandbox_switch_1" in seed["entities"]


def test_catalog_is_opt_in(plan, tmp_path):
    plan["rts"] = True
    with pytest.raises(ValueError, match="selection or construction"):
        assemble_game_ir_v3(GamePlan3D.model_validate(plan))
    plan.pop("rts")
    plan.pop("build")
    ir = assemble_game_ir_v3(GamePlan3D.model_validate(plan))
    project = Path(integrate_godot_project("ordinary", ir, workspace_path=tmp_path))
    nodes, _ = _tree(project)
    assert "HUD/Build" not in nodes and "HUD/Selection" not in nodes
    assert not (project / "scripts/modules/build_3d.gd").exists()
    assert "build" not in json.loads((project / "data/world_3d.json").read_bytes())


async def test_worker_trace_replay(tmp_path, worker_socket):
    async def simulate(command, project, env, log):
        driver = project / "scripts/bot_player/bot_player.gd"
        assert driver.read_bytes() == Path(live.__file__).with_suffix(".gd").read_bytes()
        assert (project / "scripts/modules/build_3d.gd").is_file()
        if "--import" not in command:
            assert command[:2] == ["xvfb-run", "-a"]
        log.write_bytes((EVIDENCE / log.name).read_bytes())
        return 0

    worker_socket.side_effect = simulate
    live.check_build(await live.run_build(tmp_path))
    assert worker_socket.await_count == 2
    assert not list(tmp_path.glob("candidate-*/godot_project/scripts/bot_player"))


@pytest.mark.parametrize(("path", "bad"), [
    (("initial", "visible"), False),
    (("rotated", "pose"), [2.31, 0, -2.14, 90]),
    (("rotated", "coins"), 5),
    (("once", "coins"), 0),
    (("once", "bodies", 0, "solid"), False),
    (("once", "same"), False),
    (("commits", 0, 2), 2),
    (("receipts", 3, 0), "ok"),
    (("rejections", "same", "count"), 2),
    (("rejections", "partial", "unchanged"), False),
    (("rejections", "wall", "coins"), 0),
    (("rejections", "support", "text"), "Ready"),
    (("rejections", "funds", "unchanged"), False),
    (("returned", "bodies"), []),
    (("loaded", "bodies", 0, "id"), "changed"),
])
def test_reject_false_evidence(path, bad):
    lines = (EVIDENCE / "bot.log").read_text().splitlines()
    (report,) = (json.loads(line[4:]) for line in lines if line.startswith("H24 "))
    target = report
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = bad
    with pytest.raises(AssertionError):
        live.check_build(report)
