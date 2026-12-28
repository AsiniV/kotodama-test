"""H21 offline. Exercise public prompt admission, v3 building and the mocked worker CLI."""

import json
from pathlib import Path

import pytest

from backend.core import paths
from backend.schemas.agent_schemas import GamePlan3D, parse_game_ir
from backend.services.godot_integrator import integrate_godot_project
from backend.services.ir3_planner import assemble_game_ir_v3, is_web_plan
from backend.services.ir_validator import validate_game_ir
from tests.generation import test_ir3_planner as h11
from tests.live import ir3_selection as live
from tests.test_ir3_scene import _payload, _tree

planner = h11.planner
EVIDENCE = Path(__file__).parent / "live/artifacts/h21"


@pytest.fixture(autouse=True)
def core(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")


@pytest.fixture
def plan():
    return json.loads(live.FIXTURE.read_bytes())


async def test_prompt_to_rts_via_fixed_router(planner, plan, tmp_path):
    api, calls, replies = planner
    text = "3D RTS с выделением рамкой. Лучник (ID archer), страж (ID guard) и разведчик (ID scout) против врага."
    replies.append({"unsupported": [], "plan": plan})
    response = await api.post(h11.START.split("?")[0], json={"text_description": text})
    assert response.status_code == 200 and response.json()["status"] == "planned"
    (request,) = calls
    system, user = request["messages"]
    assert user["content"] == text and '"rts":true' in system["content"]
    assert '"rts"' in json.dumps(request["response_format"]["json_schema"])
    compiled = GamePlan3D.model_validate(response.json()["plan"])
    assert compiled == GamePlan3D.model_validate(plan) and not is_web_plan(compiled)
    ir = parse_game_ir(response.json()["game_ir"])
    plan["entities"].reverse()
    assert ir == assemble_game_ir_v3(GamePlan3D.model_validate(plan))
    project = Path(integrate_godot_project("test", ir, workspace_path=tmp_path))
    modes = json.loads((project / "data/modes_3d.json").read_bytes())
    assert modes["start"] == "walk"
    assert modes["modes"]["rts"] == {
        "mode_id": "rts",
        "controls": "pointer",
        "camera": "rts",
        "ui": "map",
        "allowed_actions": ["select", "interact"],
    }
    for source, target in (("walk", "rts"), ("rts", "walk")):
        assert modes["routes"]["field"][source] == {
            "rts_switch_0": {"target": target, "action": "interact", "condition": True}
        }
    nodes, _ = _tree(project)
    assert [name for name, node in nodes.items() if node["type"] == "Camera3D"] == ["Zone_field/View/Camera3D"]
    assert nodes["Zone_field/Entity_rts_switch_0"]["type"] == "Area3D"
    assert nodes["Zone_field/Player/Navigator"]["type"] == "NavigationAgent3D"
    assert nodes["Zone_field/Player/WalkInput"]["type"] == "Node"
    assert nodes["Zone_field/Player"]["metadata/team"] == '"blue"'
    assert nodes["Zone_field/Entity_foe"]["metadata/team"] == '"red"'
    assert "metadata/team" not in nodes["Zone_field/Entity_visitor"]
    assert not any(name.endswith("/Melee") for name in nodes)
    assert nodes["HUD/Selection"]["script"] == 'ExtResource("Selection")'
    assert nodes["HUD/Selection"]["mouse_filter"] == "2" and nodes["HUD/Selection"]["visible"] == "false"
    modules = project / "scripts/modules"
    assert not (modules / "brain_3d.gd").exists()
    assert [p.name for p in modules.glob("*.gd") if "func _unhandled_input(" in p.read_text()] == [
        "game_mode_manager.gd"
    ]
    assert (modules / "rts_selection.gd").read_bytes() == (
        paths.REPO_ROOT / "backend/services/godot_v3/rts_selection.gd"
    ).read_bytes()


@pytest.mark.parametrize("bad", ["res://unit.gd", {"script": "custom"}, 1, ["archer"]])
async def test_reject_executable_or_preselected_input(planner, plan, bad):
    api, calls, replies = planner
    plan["rts"] = bad
    replies.extend([{"unsupported": [], "plan": plan}] * 2)
    result = await api.post(h11.START, json={"text_description": "3D RTS с выбором персонажей"})
    assert result.status_code == 502 and len(calls) == 2


def test_switch_id_is_reserved_and_combat_stays_in_direct_mode(plan):
    plan["entities"][-1]["entity_id"] = "rts_switch_0"
    plan["combat_zones"] = ["field"]
    plan["player_combat"]["melee"] = {"damage": 1, "radius": 1, "cooldown_ms": 400}
    graph = assemble_game_ir_v3(GamePlan3D.model_validate(plan)).mode_graph
    assert {edge.trigger_id for edge in graph.transitions} == {"rts_switch_1"}
    assert graph.start_mode_id == "combat"
    assert [m.mode_id for m in graph.modes if "attack" in m.allowed_actions] == ["combat"]


def test_legacy_pointer_mode_does_not_opt_in(tmp_path):
    project = Path(integrate_godot_project("mode", _payload("mode"), workspace_path=tmp_path))
    nodes, _ = _tree(project)
    assert "HUD/Selection" not in nodes
    assert not (project / "scripts/modules/rts_selection.gd").exists()


@pytest.mark.parametrize(
    ("case", "code"),
    [
        ("foreign", "selection.team"),
        ("invisible", "selection.team"),
        ("attack", "selection.mode"),
        ("controls", "selection.mode"),
        ("ui", "selection.mode"),
        ("conditional", "selection.exit"),
        ("bad_camera", "selection.exit"),
        ("unreachable", "selection.unreachable"),
        ("teleport", "selection.exit"),
        ("injected", "schema.invalid"),
    ],
)
def test_invalid_context_fails_before_build(plan, tmp_path, case, code):
    ir = assemble_game_ir_v3(GamePlan3D.model_validate(plan)).model_dump()
    graph = ir["mode_graph"]
    mode = graph["modes"][1]
    if case == "foreign":
        ir["player_combat"]["team"] = "unknown"
    elif case == "invisible":
        for entity in ir["entities"]:
            entity["components"]["visible"] = False
    elif case == "attack":
        mode["allowed_actions"].append("attack")
    elif case in ("controls", "ui"):
        mode[case] = "character" if case == "controls" else "hud"
    elif case == "conditional":
        graph["transitions"][1]["condition"] = {"flag": "wait"}
    elif case == "bad_camera":
        graph["modes"][0]["camera"] = "missing"
    elif case == "unreachable":
        graph["transitions"] = []
        graph["terminal_states"] = [{"zone_id": "field", "mode_id": "walk"}]
    elif case == "teleport":
        graph["transitions"][1]["entry_point_id"] = "rts_switch_0"
    else:
        mode["selection"] = ["foe"]
    assert code in validate_game_ir(ir).error_codes
    with pytest.raises(ValueError):
        integrate_godot_project("bad", ir, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())


async def test_worker_trace_replay(tmp_path, worker_socket):
    async def simulate(command, project, env, log):
        driver = project / "scripts/bot_player/bot_player.gd"
        assert driver.read_bytes() == Path(live.__file__).with_suffix(".gd").read_bytes()
        assert (project / "scripts/modules/rts_selection.gd").is_file()
        if "--import" not in command:
            assert command[:2] == ["xvfb-run", "-a"]
        log.write_bytes((EVIDENCE / log.name).read_bytes())
        return 0

    worker_socket.side_effect = simulate
    live.check_selection(await live.run_selection(tmp_path))
    assert worker_socket.await_count == 2
    assert not list(tmp_path.glob("candidate-*/godot_project/scripts/bot_player"))


@pytest.mark.parametrize(
    ("path", "incorrect"),
    [
        (("windows", 1, "viewport"), [960, 540]),
        (("windows", 1, "box"), ["archer", "guard", "foe"]),
        (("windows", 0, "box"), [*live.ALLIES, "rear"]),
        (("windows", 0, "pair"), live.ALLIES),
        (("windows", 0, "one"), []),
        (("windows", 1, "enemy"), ["foe"]),
        (("windows", 1, "ui_changes"), 1),
        (("windows", 0, "covered"), False),
        (("windows", 1, "behind"), False),
        (("windows", 0, "rebound"), False),
        (("windows", 0, "pan"), 0),
        (("windows", 1, "zoom_in"), 50),
        (("windows", 1, "after_pause"), []),
        (("orders",), 1),
        (("cleared",), live.ALLIES),
        (("returned",), False),
        (("bindings",), False),
        (("drift",), 0.1),
        (("walk",), 0),
    ],
)
def test_reject_false_evidence(path, incorrect):
    lines = (EVIDENCE / "bot.log").read_text().splitlines()
    (report,) = (json.loads(line[4:]) for line in lines if line.startswith("H21 "))
    field = report
    for key in path[:-1]:
        field = field[key]
    field[path[-1]] = incorrect
    with pytest.raises(AssertionError):
        live.check_selection(report)
