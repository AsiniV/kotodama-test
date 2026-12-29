"""H49 offline. Use the regular planner, builder and worker protocol, with local replies only."""

import json
from pathlib import Path

import pytest

from backend.core import paths
from backend.schemas.agent_schemas import GamePlan3D
from backend.services.godot_integrator import integrate_godot_project
from backend.services.ir3_planner import assemble_game_ir_v3
from tests.generation import test_ir3_planner as h11
from tests.live import ir3_flight as live
from tests.test_ir3_scene import _geometry, _payload, _tree

planner = h11.planner
START = "/api/v1/generation/start-prompt"
EVIDENCE = Path(__file__).parent / "live/artifacts/h49"


@pytest.fixture(autouse=True)
def core(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")


def _world():
    return assemble_game_ir_v3(GamePlan3D.model_validate_json(live.PLAN.read_bytes())).model_dump()


async def test_prompt_to_two_islands(planner, tmp_path):
    api, calls, replies = planner
    text = "3D: взлети с острова (ID pine), облети стену и сядь на второй остров (ID reef)."
    replies.append({"unsupported": [], "plan": json.loads(live.PLAN.read_bytes())})
    response = await api.post(START, json={"text_description": text})
    assert response.status_code == 200 and response.json()["status"] == "planned"
    system, user = calls[0]["messages"]
    assert '"flight"' in system["content"] and user["content"] == text and text not in system["content"]
    ir = response.json()["game_ir"]
    assert ir == _world()
    project = Path(integrate_godot_project("islands", ir, workspace_path=tmp_path))
    nodes, resources = _tree(project)
    zone = "Zone_sky"
    assert zone + "/Floor" not in nodes and zone + "/Walkable" not in nodes
    assert zone + "/Player/Navigator" not in nodes and zone + "/Player/WalkInput" in nodes
    assert _geometry(nodes, resources, zone + "/Wall")["size"] == "Vector3(0.5, 6.0, 4)"
    assert json.loads(nodes[zone]["metadata/flight"]) == ir["flight"]
    modes = json.loads((project / "data/modes_3d.json").read_bytes())
    assert modes["start"] == "walk"
    for pad, y in (("pine", 0), ("reef", 1)):
        island = zone + "/Island_" + pad
        assert nodes[island]["type"] == "StaticBody3D"
        assert nodes[island]["metadata/flight_pad"] == f'"{pad}"'
        assert _geometry(nodes, resources, island)["size"] == "Vector3(3.6, 0.8, 3.6)"
        assert float(nodes[island]["position"].split(", ")[1]) + 0.4 == y
        assert nodes[zone + "/Entity_" + pad]["type"] == "Area3D"
        for source, target, action in (("walk", "flight", "takeoff"), ("flight", "walk", "land")):
            assert modes["routes"]["sky"][source][pad] == {"target": target, "action": action, "condition": True}
    for path in ("scripts/core/signal_bus.gd", "scripts/core/input_manager.gd", "scripts/core/state_machine.gd"):
        assert (project / path).read_bytes() == (paths.template_path() / path).read_bytes()


async def test_air_navigation_is_still_outside_the_catalog(planner):
    api, calls, replies = planner
    replies.append({"unsupported": ["flying_ai"], "plan": None})
    result = await api.post(START, json={"text_description": "3D: враг сам летит к цели между островами"})
    assert result.status_code == 422 and len(calls) == 1
    assert result.json()["detail"] == {"code": "UNSUPPORTED_3D_MECHANIC", "unsupported": ["flying_ai"]}


def test_nondefault_limits_reach_the_built_player(tmp_path):
    ir = _world()
    ir["flight"].update(max_height=2.5, vertical_speed=1.5, speed=4, fall_y=-4)
    ir["entities"].reverse()
    project = Path(integrate_godot_project("low", ir, workspace_path=tmp_path))
    nodes, _ = _tree(project)
    assert json.loads(nodes["Zone_sky"]["metadata/flight"]) == ir["flight"]
    assert nodes["Zone_sky"]["metadata/respawn"] == "Vector3(-4.0, 0.0, 0.0)"


async def test_prompt_rejects_ground_navigation_and_untrusted_script(planner):
    api, calls, replies = planner
    plan = json.loads(live.PLAN.read_bytes())
    replies.extend([
        {"unsupported": [], "plan": {**plan, "navigation": True}},
        {"unsupported": [], "plan": {**plan, "flight": {"script": "res://bad.gd"}}},
    ])
    result = await api.post(START, json={"text_description": "3D: полёт между островами и воздушный ИИ"})
    assert result.status_code == 502 and len(calls) == 2
    assert "Flight needs one zone" in calls[1]["messages"][-1]["content"]


@pytest.mark.parametrize(("key", "value"), [
    ("max_height", 0.9), ("max_height", 20), ("speed", 0), ("speed", 80), ("vertical_speed", -1),
    ("vertical_speed", float("inf")), ("fall_y", 0), ("fall_y", float("nan")), ("landing_id", "pine"),
    ("launch_id", "../outside"), ("script", "res://other.gd"),
])
def test_bad_limits_and_bindings_never_reach_a_candidate(tmp_path, key, value):
    ir = _world()
    ir["flight"][key] = value
    with pytest.raises(ValueError, match="flight|duplicate"):
        integrate_godot_project("bad", ir, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("change", ["spawn", "tilt", "nav", "pad", "route", "camera"])
def test_raw_ir_cannot_bypass_the_profile(tmp_path, change):
    ir = _world()
    if change == "spawn":
        ir["spawn_transform"]["position"]["x"] = 0
    elif change == "tilt":
        ir["zones"][0]["transform"]["rotation_degrees"]["z"] = 10
    elif change == "nav":
        ir["navigation"] = True
    elif change == "pad":
        ir["entities"][1]["transform"]["position"]["y"] = -2
    elif change == "route":
        ir["mode_graph"]["transitions"][2]["action"] = "move"
    else:
        ir["mode_graph"]["modes"][1]["camera"] = "follow"
    with pytest.raises(ValueError, match="flight.binding"):
        integrate_godot_project("bad", ir, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())


def test_plain_rooms_still_use_h05(tmp_path):
    project = Path(integrate_godot_project("walk", _payload("minimal"), workspace_path=tmp_path))
    nodes, _ = _tree(project)
    assert not list(project.rglob("*flight*"))
    assert "Zone_courtyard/Floor" in nodes
    assert nodes["Zone_courtyard/Player"]["script"] == 'ExtResource("Walk")'
    assert nodes["GameModeManager"]["script"] == 'ExtResource("GameModeManager")'
    for name in ("walk_3d.gd", "game_mode_manager.gd"):
        assert (project / "scripts/modules" / name).read_bytes() == (
            paths.REPO_ROOT / "backend/services/godot_v3" / name
        ).read_bytes()


@pytest.mark.parametrize("case", live.CASES)
async def test_worker_replay(tmp_path, worker_socket, case):
    async def simulate(command, project, env, log):
        assert (project / "scripts/bot_player/bot_player.gd").read_bytes() == Path(live.__file__).with_suffix(
            ".gd"
        ).read_bytes()
        scene = (project / "scenes/room_3d.tscn").read_text()
        assert ("Zone_sky/Curb" in scene) == (case == "blocked")
        assert "flight_3d.gd" in scene and "flight_mode_3d.gd" in scene
        modes = json.loads((project / "data/modes_3d.json").read_bytes())
        assert modes["routes"]["sky"]["flight"]["reef"]["condition"] is (case != "locked")
        log.write_bytes((EVIDENCE / case / log.name).read_bytes())
        return 0

    worker_socket.side_effect = simulate
    report = await live.run_flight(tmp_path, case)
    assert worker_socket.await_count == 2
    assert not list(tmp_path.glob("candidate-*/godot_project/scripts/bot_player"))
    live.check_flight(report, case)
    if case != "crossing":
        report["landing"] = "walk"
        with pytest.raises(AssertionError):
            live.check_flight(report, case)


@pytest.mark.parametrize(("key", "bad"), [
    ("falls", [[True, -3.1], [True, -3.1]]), ("falls", []), ("no_floor", "walk"), ("partial", "walk"),
    ("max_speed", 5.2), ("max_y", 3.2), ("wall", [1, 3, 0]), ("crossing", [0, 2, 0]), ("grounded", False),
    ("dropping", [4, 1, 3]), ("fresh", [-4, 0, 0]), ("decision", "unavailable"), ("collider", "North"),
])
def test_reject_false_pass(key, bad):
    log = (EVIDENCE / "crossing/bot.log").read_text()
    (report,) = (json.loads(line[4:]) for line in log.splitlines() if line.startswith("H49 "))
    report[key] = bad
    with pytest.raises(AssertionError):
        live.check_flight(report, "crossing")
