"""H05 offline. Inspect candidates and replay a recorded report with the worker CLI mocked."""

import json
from pathlib import Path

import pytest

from backend.core import paths
from backend.services.godot_integrator import integrate_godot_project
from tests.live import ir3_walk
from tests.test_ir3_scene import _payload, _tree

EVIDENCE = Path(__file__).parent / "live/artifacts/h05"


@pytest.fixture(autouse=True)
def core(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")


def test_only_the_player_has_a_walker_and_an_input_source(tmp_path):
    payload = _payload("workshop")
    payload["entities"][-1]["entity_id"] = "player"
    project = Path(integrate_godot_project("walk", json.dumps(payload), workspace_path=tmp_path))
    settings = (project / "project.godot").read_text()
    manager = "scripts/core/input_manager.gd"
    assert f'InputManager="*res://{manager}"' in settings
    assert (project / manager).read_bytes() == (paths.template_path() / manager).read_bytes()
    nodes, _ = _tree(project)
    player = "Zone_west-hall/Player"
    assert nodes[player]["type"] == nodes["Zone_west-hall/Entity_player"]["type"] == "CharacterBody3D"
    assert {path: node["script"] for path, node in nodes.items() if "script" in node} == {
        ".": 'ExtResource("Room")',
        "GameModeManager": 'ExtResource("GameModeManager")',
        player: 'ExtResource("Walk")',
        player + "/WalkInput": 'ExtResource("WalkInput")',
    }
    modules = project / "scripts/modules"
    executor = (modules / "walk_3d.gd").read_text()
    source = (modules / "walk_input_3d.gd").read_text()
    assert "module_desired_move_3d" in source and "module_desired_move_3d" in executor
    assert executor.count("move_and_slide()") == 1 and "Input." not in executor
    assert "move_and_slide" not in source and "velocity" not in source


@pytest.mark.parametrize(
    ("controls", "move", "enabled"),
    [
        ("character", True, True),
        ("character", False, False),
        ("pointer", True, False),
    ],
)
def test_direct_input_respects_start_mode(tmp_path, controls, move, enabled):
    payload = _payload("cafe")
    modes = payload["mode_graph"]["modes"]
    modes[0]["controls"] = controls
    if not move:
        modes[0]["allowed_actions"].remove("move")
    modes.reverse()
    nodes, _ = _tree(Path(integrate_godot_project("walk", payload, workspace_path=tmp_path)))
    assert nodes["Zone_cafe/Player"]["script"] == 'ExtResource("Walk")'
    assert ("Zone_cafe/Player/WalkInput" in nodes) is enabled


def test_ir_cannot_supply_a_second_controller(tmp_path):
    payload = _payload("workshop")
    payload["entities"][-1]["components"]["controller"] = "res://scripts/modules/walk_3d.gd"
    with pytest.raises(ValueError, match="controller"):
        integrate_godot_project("walk", payload, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())


async def test_worker_replay(tmp_path, worker_socket):
    async def simulate(command, project, env, log):
        assert (project / "scripts/modules/walk_3d.gd").is_file()
        assert (project / "scripts/bot_player/bot_player.gd").read_bytes() == Path(ir3_walk.__file__).with_suffix(
            ".gd"
        ).read_bytes()
        log.write_bytes((EVIDENCE / ("import.log" if "--import" in command else "bot.log")).read_bytes())
        return 0

    worker_socket.side_effect = simulate
    report = await ir3_walk.run_walk(tmp_path)
    assert worker_socket.await_count == 2
    assert not list(tmp_path.glob("candidate-*/godot_project/scripts/bot_player"))
    ir3_walk.check_walk(report)


@pytest.mark.parametrize(
    ("key", "incorrect"),
    [
        ("forward_112", [0, -1]),
        ("diagonal_112", [-1.3, -0.55]),
        ("aligned", [2, 0]),
        ("ai_last", [0, 1]),
        ("release", [0.05, 0]),
        ("off_floor", 1),
        ("wall_x", 5.2),
    ],
)
def test_reject_incorrect_measurement(key, incorrect):
    lines = (EVIDENCE / "bot.log").read_text().splitlines()
    (report,) = (json.loads(line[4:]) for line in lines if line.startswith("H05 "))
    report[key] = incorrect
    with pytest.raises(AssertionError):
        ir3_walk.check_walk(report)
