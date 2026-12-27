"""H08 offline. Build through the public entry and exercise dispatch with a scripted worker CLI."""

import json
from pathlib import Path

import pytest

from backend.core import paths
from backend.services.godot_integrator import integrate_godot_project
from tests.live import ir3_mode
from tests.test_ir3_scene import _payload, _tree

EVIDENCE = Path(__file__).parent / "live/artifacts/h08"


@pytest.fixture(autouse=True)
def core(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")


def build(tmp_path, payload):
    project = Path(integrate_godot_project("modes", json.dumps(payload), workspace_path=tmp_path))
    return project, json.loads((project / "data/modes_3d.json").read_bytes())


def test_one_room_router_fixed_bindings_and_one_camera(tmp_path):
    payload = _payload("mode")
    project, plan = build(tmp_path, payload)
    nodes, _ = _tree(project)
    assert [name for name, node in nodes.items() if node["type"] == "Camera3D"] == ["Zone_studio/View/Camera3D"]
    assert nodes["Zone_studio/View/Camera3D"]["current"] == "true"
    assert nodes["GameModeManager"]["process_mode"] == "3"  # Can resume on Escape.
    assert nodes["HUD/Mode"]["type"] == nodes["HUD/Tokens"]["type"] == "Label"
    settings = (project / "project.godot").read_text()
    for name, file in (
        ("SignalBus", "signal_bus"),
        ("StateMachine", "state_machine"),
        ("InputManager", "input_manager"),
    ):
        path = f"scripts/core/{file}.gd"
        assert settings.count(f'{name}="*res://{path}"') == 1
        assert (project / path).read_bytes() == (paths.template_path() / path).read_bytes()
    assert "[input]" not in settings
    modules = project / "scripts/modules"
    handlers = []
    for script in modules.glob("*.gd"):
        source = script.read_text()
        assert "InputMap.action_" not in source and "Input.action_release(" not in source
        if "func _unhandled_input(" in source:
            handlers.append(script.name)
    assert handlers == ["game_mode_manager.gd"]
    assert (modules / handlers[0]).read_bytes() == (
        paths.REPO_ROOT / "backend/services/godot_v3" / handlers[0]
    ).read_bytes()
    # Both direct adapters are available even though the start context is pointer.
    for script, path in (
        ("GameModeManager", "GameModeManager"),
        ("WalkInput", "Zone_studio/Player/WalkInput"),
        ("InteractInput", "Zone_studio/Player/InteractInput"),
    ):
        assert [p for p, n in nodes.items() if n.get("script") == f'ExtResource("{script}")'] == [path]
    assert plan["start"] == "overview"
    assert plan["modes"] == {m["mode_id"]: m for m in payload["mode_graph"]["modes"]}
    assert plan["routes"]["studio"]["overview"]["switch"] == {
        "target": "direct",
        "action": "interact",
        "condition": True,
    }
    assert plan["routes"]["studio"]["direct"]["switch"]["target"] == "overview"
    assert plan["routes"]["studio"]["overview"]["panel"]["condition"] == {"flag": "panel"}
    assert "missing_panel" in json.dumps(plan)
    assert all(
        b"missing_panel" not in p.read_bytes() for p in project.rglob("*") if p.is_file() and p.suffix != ".json"
    )


def test_local_position_preserving_edges_and_stable_order(tmp_path):
    payload = _payload("cafe")
    graph = payload["mode_graph"]
    _, plan = build(tmp_path, payload)
    assert plan["routes"]["cafe"]["direct"] == {"map": {"action": "inspect", "target": "overview", "condition": True}}
    graph["modes"].reverse()
    graph["transitions"].reverse()
    assert build(tmp_path, payload)[1] == plan
    graph["transitions"][-1]["entry_point_id"] = "cafe_entry"
    assert "direct" not in build(tmp_path, payload)[1]["routes"]["cafe"]


def test_graphless_keeps_original_view_and_controls(tmp_path):
    project, plan = build(tmp_path, _payload("minimal"))
    assert plan["routes"] == {}
    assert plan["modes"] == {
        plan["start"]: {
            "mode_id": plan["start"],
            "controls": "character",
            "camera": "overhead",
            "ui": "hud",
            "allowed_actions": ["move", "interact"],
        }
    }
    nodes, _ = _tree(project)
    assert "HUD" not in nodes and "Zone_courtyard/Player/WalkInput" in nodes


@pytest.mark.parametrize(
    ("key", "invalid"),
    [
        ("controls", "res://custom.gd"),
        ("camera", 'follow"]\n[node name="other'),
        ("script", "untrusted"),
        ("allowed_actions", ["select", "attack"]),
    ],
)
def test_invalid_mode_never_writes_a_candidate(tmp_path, key, invalid):
    payload = _payload("mode")
    payload["mode_graph"]["modes"][1][key] = invalid
    with pytest.raises(ValueError, match="mode_graph"):
        build(tmp_path, payload)
    assert not list(tmp_path.iterdir())


async def test_worker_replay(tmp_path, worker_socket):
    async def simulate(command, project, env, log):
        observer = project / "scripts/bot_player/bot_player.gd"
        assert observer.read_bytes() == Path(ir3_mode.__file__).with_suffix(".gd").read_bytes()
        assert (project / "scripts/modules/game_mode_manager.gd").is_file()
        log.write_bytes((EVIDENCE / ("import.log" if "--import" in command else "bot.log")).read_bytes())
        return 0

    worker_socket.side_effect = simulate
    report = await ir3_mode.run_mode(tmp_path)
    assert worker_socket.await_count == 2
    assert not list(tmp_path.glob("candidate-*/godot_project/scripts/bot_player"))
    ir3_mode.check_mode(report)


@pytest.mark.parametrize(
    ("path", "incorrect"),
    [
        (("steps", 14, "room"), False),
        (("steps", 9, "camera"), False),
        (("steps", 0, "router"), False),
        (("steps", 19, "bindings"), False),
        (("steps", 4, "projection"), 1),
        (("steps", 12, "events"), 16),
        (("actions", 3, 1), "attack"),
        (("changes", 19, 1), "direct"),
        (("after_failure", "ui"), ""),
        (("failed", "ok"), True),
        (("unknown", "reason"), "prepare_failed"),
        (("reentrant", "ok"), True),
        (("pause_events",), 1),
        (("held_drift",), 0.05),
        (("reverse_walk",), 0),
        (("follow_error",), 0.2),
        (("world_unchanged",), False),
    ],
)
def test_reject_incorrect_evidence(path, incorrect):
    lines = (EVIDENCE / "bot.log").read_text().splitlines()
    (report,) = (json.loads(line[4:]) for line in lines if line.startswith("H08 "))
    field = report
    for key in path[:-1]:
        field = field[key]
    field[path[-1]] = incorrect
    with pytest.raises(AssertionError):
        ir3_mode.check_mode(report)
