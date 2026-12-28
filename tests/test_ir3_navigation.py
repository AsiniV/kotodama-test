"""H16 offline. Real prompt admission and v3 builder, recorded motion, mocked transports."""

import json
from pathlib import Path

import pytest

from backend.core import paths
from backend.schemas.agent_schemas import GamePlan3D, parse_game_ir
from backend.services.godot_integrator import integrate_godot_project
from backend.services.ir3_planner import assemble_game_ir_v3, is_web_plan
from backend.services.ir_validator import validate_game_ir
from tests.generation import test_ir3_planner as h11
from tests.live import ir3_navigation as live
from tests.test_ir3_scene import _tree

planner = h11.planner
EVIDENCE = Path(__file__).parent / "live/artifacts/h16"


@pytest.fixture(autouse=True)
def core(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")


@pytest.fixture
def world():
    return json.loads(live.FIXTURE.read_bytes())


async def test_navigation_prompt_to_opt_in_walker(planner, tmp_path):
    api, calls, replies = planner
    reply = h11.proposal()
    reply["plan"]["navigation"] = True
    replies.append(reply)
    text = "3D игра с жетоном и поиском пути в обход препятствий."
    response = await api.post(h11.START.split("?")[0], json={"text_description": text})
    assert response.status_code == 200 and response.json()["status"] == "planned"
    (request,) = calls
    system, user = request["messages"]
    assert '"navigation":true' in system["content"] and user["content"] == text
    assert "navigation" in json.dumps(request["response_format"]["json_schema"])
    plan = GamePlan3D.model_validate(response.json()["plan"])
    assert plan.navigation and not is_web_plan(plan)
    ir = parse_game_ir(response.json()["game_ir"])
    assert ir.navigation and ir == assemble_game_ir_v3(plan)
    project = Path(integrate_godot_project("test", ir, workspace_path=tmp_path))
    nodes, _ = _tree(project)
    assert nodes["Zone_cafe/Walkable"]["type"] == "NavigationRegion3D"
    assert nodes["Zone_cafe/Player/Navigator"]["type"] == "NavigationAgent3D"
    assert nodes["Zone_cafe/Player/WalkInput"]["type"] == "Node"


async def test_invalid_navigation_cannot_supply_a_script(planner):
    api, calls, replies = planner
    bad = h11.proposal()
    bad["plan"]["navigation"] = {"script": "res://custom.gd"}
    replies.extend([bad, bad])
    response = await api.post(h11.START, json={"text_description": "3D: поиск пути"})
    assert len(calls) == 2 and response.status_code == 502


def test_one_navigator_uses_existing_body_and_each_destination_has_its_own_region(tmp_path, world):
    project = Path(integrate_godot_project("hall", world, workspace_path=tmp_path))
    nodes, resources = _tree(project)
    body = "Zone_hall/Player"
    assert nodes[body]["script"] == 'ExtResource("Walk")'
    assert resources[nodes[body + "/Collision"]["shape"]]["radius"] == "0.35"
    assert [p for p, n in nodes.items() if n["type"] == "NavigationAgent3D"] == [body + "/Navigator"]
    assert nodes[body + "/Navigator"]["script"] == 'ExtResource("Navigator")'
    assert nodes["Zone_hall/Entity_blocker"]["type"] == "CharacterBody3D"
    assert nodes["Zone_hall/Entity_door"]["type"] == "Area3D"
    assert nodes["Zone_hall/Entity_hall_entry"]["type"] == "Marker3D"
    assert nodes["Zone_hall/Entity_divider"]["type"] == nodes["Zone_hall/Entity_barrier"]["type"] == "StaticBody3D"
    assert nodes["Zone_hall/Walkable"]["type"] == "NavigationRegion3D"
    for zone in ("hall", "yard"):
        target, _ = _tree(project, f"scenes/zone_{zone}.tscn")
        assert target["Walkable"]["type"] == "NavigationRegion3D"
        assert target["Walkable"]["use_edge_connections"] == "false"
        assert not any(n["type"] == "NavigationAgent3D" for n in target.values())
    modules = project / "scripts/modules"
    for name in ("walk_3d.gd", "navigation_3d.gd"):
        assert (modules / name).read_bytes() == (paths.REPO_ROOT / "backend/services/godot_v3" / name).read_bytes()
    source = (modules / "navigation_3d.gd").read_text()
    assert "module_desired_move_3d" in source and "get_next_path_position()" in source
    assert "move_and_slide" not in source and "global_position =" not in source


def test_existing_rooms_do_not_bake_by_default(tmp_path, world):
    del world["navigation"]
    project = Path(integrate_godot_project("hall", world, workspace_path=tmp_path))
    assert not (project / "scripts/modules/navigation_3d.gd").exists()
    assert all("Navigation" not in file.read_text() for file in project.rglob("*.tscn"))


@pytest.mark.parametrize("value", [1, "true", None, ["hall"], {"radius": 0.01}])
def test_navigation_is_a_closed_capability(tmp_path, world, value):
    world["navigation"] = value
    with pytest.raises(ValueError, match="navigation"):
        integrate_godot_project("bad", world, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("case", ["player", "entry", "zone", "oversized"])
def test_require_metric_frame_and_bounded_bake_only_when_enabled(tmp_path, world, case):
    if case == "oversized":
        world["zones"][1]["room"]["depth"] = 1e9
    elif case == "zone":
        world["zones"][1]["transform"]["rotation_degrees"]["x"] = 45
    else:
        frame = world["spawn_transform"]
        if case == "entry":
            frame = next(e["transform"] for e in world["entities"] if e["entity_id"] == "hall_entry")
        frame["scale"] = {"x": 2, "y": 2, "z": 2}
    assert validate_game_ir(world).error_codes == {
        "navigation.room_size" if case == "oversized" else "navigation.transform"
    }
    with pytest.raises(ValueError, match="navigation"):
        integrate_godot_project("bad", world, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())
    assert validate_game_ir(dict(world, navigation=False)).ok


async def test_worker_trace_replay(tmp_path, worker_socket):
    async def simulate(command, project, env, log):
        driver = project / "scripts/bot_player/bot_player.gd"
        assert driver.read_bytes() == Path(live.__file__).with_suffix(".gd").read_bytes()
        assert (project / "scripts/modules/navigation_3d.gd").exists()
        if "--import" not in command:
            assert command[:2] == ["xvfb-run", "-a"]
        log.write_bytes((EVIDENCE / log.name).read_bytes())
        return 0

    worker_socket.side_effect = simulate
    report = await live.run_navigation(tmp_path)
    live.check_navigation(report)
    assert worker_socket.await_count == 2
    assert not list(tmp_path.glob("candidate-*/godot_project/scripts/bot_player"))


@pytest.fixture
def trace():
    lines = (EVIDENCE / "bot.log").read_text().splitlines()
    return json.loads(next(line[4:] for line in lines if line.startswith("H16 ")))


@pytest.mark.parametrize(
    ("path", "incorrect"),
    [
        (("loads", 2, 2), 123),
        (("doors", 0, 2), "spawn"),
        (("legs", 0, "paths", 0, "radius"), 0.1),
        (("legs", 0, "paths", 0, "direct_hit"), ""),
        (("legs", 1, "paths", 0, "on_mesh"), 1),
        (("legs", 1, "paths", 0, "end_error"), 0),
        (("legs", 1, "reason"), "stuck"),
        (("legs", 3, "paths", 0, "iteration"), 1),
        (("legs", 3, "paths", 0, "regions"), 2),
        (("legs", 3, "positions", 50), [2, 0, 0]),
        (("legs", 5, "reason"), "unreachable"),
        (("legs", 5, "contacts"), []),
        (("legs", 7, "grounded"), False),
        (("legs", 7, "rest"), [0, 0, 0]),
    ],
)
def test_reject_incomplete_or_false_evidence(trace, path, incorrect):
    field = trace
    for part in path[:-1]:
        field = field[part]
    field[path[-1]] = incorrect
    with pytest.raises(AssertionError):
        live.check_navigation(trace)


@pytest.mark.parametrize("case", ["through_wall", "short", "replan"])
def test_reject_false_arrival_even_with_success_event(trace, case):
    leg = trace["legs"][-1]
    points = leg["positions"]
    if case == "replan":
        leg["paths"] *= 2
    elif case == "short":
        del points[-5:]
        leg["end"] -= 5
        leg["rest"] = points[-1]
    else:
        # Keep the endpoints, frame count and speed limit, pass straight through the divider.
        for i in range(1, len(points) - 1):
            points[i] = [a + (b - a) * i / (len(points) - 1) for a, b in zip(points[0], points[-1], strict=True)]
    with pytest.raises(AssertionError):
        live.check_navigation(trace)
