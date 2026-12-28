"""H22 offline. Use the public planner and builder, replay a local worker recording."""

import json
from pathlib import Path

import pytest

from backend.core import paths
from backend.schemas.agent_schemas import GamePlan3D, parse_game_ir
from backend.services.godot_integrator import integrate_godot_project
from backend.services.ir3_planner import assemble_game_ir_v3, is_web_plan
from backend.services.ir_validator import validate_game_ir
from tests.generation import test_ir3_planner as h11
from tests.live import ir3_group_order as live
from tests.test_ir3_scene import _tree

planner = h11.planner
EVIDENCE = Path(__file__).parent / "live/artifacts/h22"


@pytest.fixture(autouse=True)
def core(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")


@pytest.fixture
def plan():
    return json.loads(live.FIXTURE.read_bytes())


async def test_group_prompt_to_shared_navigators(planner, plan, tmp_path):
    api, calls, replies = planner
    text = "3D RTS. Групповой приказ трём работникам (ID ada, ID ben, ID cam). Бариста (ID barista) у стойки."
    replies.append({"unsupported": [], "plan": plan})
    response = await api.post(h11.START.split("?")[0], json={"text_description": text})
    assert response.status_code == 200 and response.json()["status"] == "planned"
    (request,) = calls
    system, user = request["messages"]
    assert user["content"] == text and "ledger.order.worker_id" in system["content"]
    assert "worker_id" in json.dumps(request["response_format"]["json_schema"])
    compiled = GamePlan3D.model_validate(response.json()["plan"])
    assert compiled == GamePlan3D.model_validate(plan) and not is_web_plan(compiled)
    ir = parse_game_ir(response.json()["game_ir"])
    plan["entities"].reverse()
    assert ir == assemble_game_ir_v3(GamePlan3D.model_validate(plan))
    project = Path(integrate_godot_project("test", ir, workspace_path=tmp_path))
    modes = json.loads((project / "data/modes_3d.json").read_bytes())["modes"]
    assert modes["rts"]["allowed_actions"] == ["select", "interact", "move"]
    assert modes["walk"]["allowed_actions"] == ["move", "interact"]
    seed = json.loads((project / "data/world_3d.json").read_bytes())
    assert seed["order"]["worker_id"] == "barista"
    nodes, _ = _tree(project)
    assert nodes["HUD/GroupOrder"]["script"] == 'ExtResource("GroupOrder")'
    assert nodes["HUD/Selection"]["script"] == 'ExtResource("Selection")'
    assert nodes["Zone_cafe/Walkable"]["type"] == "NavigationRegion3D"
    for key in [*live.TRIO, "barista"]:
        actor = f"Zone_cafe/Entity_{key}"
        assert nodes[actor]["script"] == 'ExtResource("Walk")'
        assert nodes[actor + "/Navigator"]["script"] == 'ExtResource("Brain")'
    modules = project / "scripts/modules"
    assert (modules / "group_order_3d.gd").read_bytes() == (
        paths.REPO_ROOT / "backend/services/godot_v3/group_order_3d.gd"
    ).read_bytes()
    assert [p.name for p in modules.glob("*.gd") if "move_and_slide(" in p.read_text()] == ["walk_3d.gd"]
    assert [p.name for p in modules.glob("*.gd") if "func _unhandled_input(" in p.read_text()] == [
        "game_mode_manager.gd"
    ]


@pytest.mark.parametrize("bad", [{"selected": ["ada"]}, {"target": [1, 0, 3]}, {"script": "res://custom.gd"}])
async def test_cannot_inject_commands(planner, plan, bad):
    api, calls, replies = planner
    plan.update(bad)
    replies.extend([{"unsupported": [], "plan": plan}] * 2)
    result = await api.post(h11.START, json={"text_description": "3D RTS с групповым приказом"})
    assert result.status_code == 502 and len(calls) == 2


def test_workers_without_cafe_and_legacy_selection(plan, tmp_path):
    plan.pop("ledger")
    plan["entities"] = [e for e in plan["entities"] if e["entity_id"] in live.TRIO]
    for mobile in (True, False):
        if not mobile:
            for entity in plan["entities"]:
                entity.pop("brain")
        ir = assemble_game_ir_v3(GamePlan3D.model_validate(plan))
        project = Path(integrate_godot_project("test", ir, workspace_path=tmp_path))
        nodes, _ = _tree(project)
        assert ("HUD/GroupOrder" in nodes) == mobile
        assert (project / "scripts/modules/group_order_3d.gd").exists() == mobile
        assert "HUD/Selection" in nodes


@pytest.mark.parametrize(
    ("case", "code"),
    [
        ("ambiguous", "brain.worker"),
        ("guest", "brain.worker"),
        ("hostile", "brain.worker"),
        ("hidden", "brain.worker"),
        ("no_team", "brain.worker"),
        ("no_nav", "brain.navigation"),
        ("no_move", "group.worker"),
        ("no_units", "group.worker"),
        ("attack", "selection.mode"),
        ("target", "schema.invalid"),
    ],
)
def test_invalid_order_context_rejected_before_writing(plan, tmp_path, case, code):
    ir = assemble_game_ir_v3(GamePlan3D.model_validate(plan)).model_dump()
    entities = {e["entity_id"]: e["components"] for e in ir["entities"]}
    actions = ir["mode_graph"]["modes"][1]["allowed_actions"]
    if case == "ambiguous":
        del ir["ledger"]["order"]["worker_id"]
    elif case == "guest":
        ir["ledger"]["order"]["worker_id"] = "guest"
    elif case == "hostile":
        entities["ben"]["combat"]["team"] = "red"
    elif case == "hidden":
        entities["cam"]["visible"] = False
    elif case == "no_team":
        entities["ben"]["combat"] = None
    elif case == "no_nav":
        ir["navigation"] = False
    elif case == "no_move":
        actions.remove("move")
    elif case == "no_units":
        ir["ledger"] = None
        for entity in entities.values():
            entity["brain"] = None
    elif case == "attack":
        actions.append("attack")
    else:
        entities["ada"]["target"] = [1, 0, 3]
    assert code in validate_game_ir(ir).error_codes
    with pytest.raises(ValueError):
        integrate_godot_project("bad", ir, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())


async def test_mock_worker_replay(tmp_path, worker_socket):
    async def simulate(command, project, env, log):
        driver = project / "scripts/bot_player/bot_player.gd"
        assert driver.read_bytes() == Path(live.__file__).with_suffix(".gd").read_bytes()
        assert (project / "scripts/modules/group_order_3d.gd").is_file()
        if "--import" not in command:
            assert command[:2] == ["xvfb-run", "-a"]
        log.write_bytes((EVIDENCE / log.name).read_bytes())
        return 0

    worker_socket.side_effect = simulate
    live.check_group(await live.run_group(tmp_path))
    assert worker_socket.await_count == 2
    assert not list(tmp_path.glob("candidate-*/godot_project/scripts/bot_player"))


@pytest.mark.parametrize(
    ("path", "incorrect"),
    [
        (("ignored",), 1),
        (("barista_drift",), 1.0),
        (("barista_orders",), 1),
        (("legs", 1, "selection"), ["barista"]),
        (("legs", 1, "positions", 90, "cam"), [-1.8, 0, 0]),
        (("legs", 1, "positions", -1, "ben"), [2.8, 0, 2]),
        (("legs", 2, "positions", 1, "ada"), [6.6, 0, 2]),
        (("legs", 3, "hud"), "completed"),
        (("legs", 5, "positions", 12, "cam"), [-5.0, 0, 0]),
        (("routes", 2, 1), "barista"),
        (("routes", 3, 3), 0.4),
        (("events", 2, "status"), "completed"),
        (("events", -1, "status"), "moving"),
        (("survivors",), live.TRIO),
    ],
)
def test_reject_false_evidence(path, incorrect):
    lines = (EVIDENCE / "bot.log").read_text().splitlines()
    (report,) = (json.loads(line[4:]) for line in lines if line.startswith("H22 "))
    field = report
    for key in path[:-1]:
        field = field[key]
    field[path[-1]] = incorrect
    with pytest.raises(AssertionError):
        live.check_group(report)
