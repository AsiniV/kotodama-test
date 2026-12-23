"""H07 offline. Build v3 sessions and replay the recorded worker output with the engine CLI mocked."""

import json
from pathlib import Path

import pytest

from backend.core import paths
from backend.services.godot_integrator import integrate_godot_project
from tests.live import ir3_state
from tests.test_ir3_scene import _payload, _tree

EVIDENCE = Path(__file__).parent / "live/artifacts/h07"


@pytest.fixture(autouse=True)
def core(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")


@pytest.mark.parametrize("name", ["minimal", "workshop", "cafe", "counter", "kiosk"])
def test_session_seed_matches_scene(tmp_path, name):
    payload = _payload(name)
    project = Path(integrate_godot_project("test-world", json.dumps(payload), workspace_path=tmp_path))
    settings = (project / "project.godot").read_text()
    state = "scripts/modules/world_state.gd"
    assert settings.count("WorldState=") == 1
    assert settings.index("SignalBus=") < settings.index(f'WorldState="*res://{state}"')
    assert (project / state).read_bytes() == (paths.REPO_ROOT / "backend/services/godot_v3/world_state.gd").read_bytes()
    nodes, _ = _tree(project)
    seed = json.loads((project / "data/world_3d.json").read_bytes())
    zone = payload["start_zone_id"]
    hero = "player_0" if name == "kiosk" else "player"
    assert seed["world_id"] == "test-world" and seed["player_id"] == hero
    assert nodes[f"Zone_{zone}/Player"]["metadata/entity_id"] == json.dumps(hero)
    assert set(seed["entities"]) == {hero, *(e["entity_id"] for e in payload.get("entities", []))}
    positions = {hero: [payload["spawn_transform"]["position"][axis] for axis in "xyz"]}
    for entity in payload.get("entities", []):
        key = entity["entity_id"]
        record = seed["entities"][key]
        assert record["zone_id"] == entity["zone_id"]
        if record["zone_id"] == zone:
            positions[key] = [entity["transform"]["position"][axis] for axis in "xyz"]
        if interaction := entity.get("components", {}).get("interactable"):
            area = nodes[f"Zone_{zone}/Entity_{key}/Interactable"]
            assert record["interactable"] == {"one_shot": True, **interaction}
            for field, value in record["interactable"].items():
                assert json.loads(area[field]) == value
    assert seed["zone_snapshot"] == {"zone_id": zone, "positions": positions}


def test_project_id_remains_data_and_seed_is_order_independent(tmp_path):
    payload = _payload("kiosk")
    project_id = 'world"\n[autoload]\nIntruder="*res://bad.gd'
    seeds = []
    for _ in range(2):
        project = Path(integrate_godot_project(project_id, payload, workspace_path=tmp_path))
        seed = (project / "data/world_3d.json").read_bytes()
        assert json.loads(seed)["world_id"] == project_id
        for path in project.rglob("*"):
            if path.is_file() and path.suffix != ".json":
                assert b"Intruder" not in path.read_bytes()
        seeds.append(seed)
        payload["entities"].reverse()
    assert seeds[0] == seeds[1]


def test_missing_world_id_never_writes_a_candidate(tmp_path):
    with pytest.raises(ValueError, match="Invalid project ID"):
        integrate_godot_project("", _payload("minimal"), workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("field", ["world_id", "player_id", "flags", "applied_operations", "zone_snapshot"])
def test_ir_cannot_inject_session_data(tmp_path, field):
    payload = _payload("counter")
    payload[field] = "forged"
    with pytest.raises(ValueError, match=field):
        integrate_godot_project("kiosk", payload, workspace_path=tmp_path)
    assert not list(tmp_path.iterdir())


async def test_worker_replay(tmp_path, worker_socket):
    async def simulate(command, project, env, log):
        observer = project / "scripts/bot_player/bot_player.gd"
        assert observer.read_bytes() == Path(ir3_state.__file__).with_suffix(".gd").read_bytes()
        assert (project / "scripts/modules/world_state.gd").is_file()
        scenario = json.loads((project.parent / "scenario.json").read_bytes())
        case = "fresh" if scenario["fresh_only"] else "session"
        log.write_bytes((EVIDENCE / case / ("import.log" if "--import" in command else "bot.log")).read_bytes())
        return 0

    worker_socket.side_effect = simulate
    reports = await ir3_state.run_state(tmp_path)
    assert worker_socket.await_count == 4
    assert not list(tmp_path.glob("candidate-*/godot_project/scripts/bot_player"))
    ir3_state.check_state(reports)


@pytest.mark.parametrize(
    ("path", "incorrect"),
    [
        (("session", "wrong_actor"), False),
        (("session", "replay"), False),
        (("session", "reentrant"), False),
        (("session", "invalid_positions"), False),
        (("session", "rejected_types", 2), False),
        (("session", "at_signal", "applied_operations"), {}),
        (("session", "replaced", "actor"), "player"),
        (("session", "replaced", "registered"), False),
        (("session", "reloaded", "state", "entities", "player_0", "inventory"), {}),
        (("session", "reloaded", "hud"), "Tokens: 2"),
        (("session", "reloaded", "position"), [0, 0, 3.2]),
        (("session", "events"), ["desk-7", "desk-7"]),
        (("fresh", "initial", "state", "flags"), {"desk-7": True}),
    ],
)
def test_reject_incorrect_evidence(path, incorrect):
    reports = {}
    for case in ("session", "fresh"):
        lines = (EVIDENCE / case / "bot.log").read_text().splitlines()
        (reports[case],) = (json.loads(line[4:]) for line in lines if line.startswith("H07 "))
    field = reports
    for key in path[:-1]:
        field = field[key]
    field[path[-1]] = incorrect
    with pytest.raises(AssertionError):
        ir3_state.check_state(reports)
