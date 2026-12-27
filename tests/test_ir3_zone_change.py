"""H09. Public v3 builds plus a local worker socket with the Godot CLI mocked."""

import json
from pathlib import Path

import pytest

from backend.core import paths
from backend.services.godot_integrator import integrate_godot_project
from tests.live import ir3_zone_change as live
from tests.test_ir3_scene import _geometry, _payload, _tree

EVIDENCE = Path(__file__).parent / "live/artifacts/h09"


@pytest.fixture(autouse=True)
def core(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")


def build(tmp_path, payload):
    return Path(integrate_godot_project("door", json.dumps(payload), workspace_path=tmp_path))


def test_door_compiles_to_isolated_rooms_with_one_player(tmp_path):
    payload = _payload("door")
    payload["zones"].reverse()
    project = build(tmp_path, payload)
    plan = json.loads((project / "data/modes_3d.json").read_bytes())
    main, _ = _tree(project)
    assert main["Zone_cafe/Player"]["metadata/entity_id"] == '"player_0"'
    assert main["Zone_cafe/Entity_door"]["type"] == "Area3D"
    assert "Zone_cellar" not in main
    candidate = "scripts/modules/zone_candidate.gd"
    assert (project / candidate).read_bytes() == (
        paths.REPO_ROOT / "backend/services/godot_v3/zone_candidate.gd"
    ).read_bytes()
    for edge in payload["mode_graph"]["transitions"]:
        src, dst = edge["source"], edge["target"]
        route = plan["routes"][src["zone_id"]][src["mode_id"]][edge["trigger_id"]]
        zone = dst["zone_id"]
        assert route == {
            "zone": zone,
            "target": dst["mode_id"],
            "entry": edge["entry_point_id"],
            "action": "interact",
            "condition": edge.get("condition", True),
        }
        nodes, resources = _tree(project, f"scenes/zone_{zone}.tscn")
        assert nodes["."]["metadata/zone_id"] == json.dumps(zone)
        assert not {"Player", "GameModeManager", "HUD"}.intersection(nodes)
        assert _geometry(nodes, resources, "Floor")["type"] == "BoxShape3D"
        assert nodes["View/Camera3D"]["current"] == "true"
        entry = nodes["Entity_" + route["entry"]]
        assert entry["type"] == "Marker3D"
        assert entry["position"] == ("Vector3(-1.0, 0.0, 1.0)" if zone == "cellar" else "Vector3(0.0, 0.0, 0.0)")
        assert {k for k in nodes if k.startswith("Entity_") and "/" not in k} == {
            "Entity_" + e["entity_id"] for e in payload["entities"] if e["zone_id"] == zone
        }


@pytest.mark.parametrize("bad", [{"entry_point_id": "cafe_entry"}, {"entry_point_id": None}, {"scene": "res://bad.gd"}])
def test_reject_bad_destination_before_writing(tmp_path, bad):
    payload = _payload("door")
    payload["mode_graph"]["transitions"][0].update(bad)
    with pytest.raises(ValueError, match="mode_graph"):
        build(tmp_path, payload)
    assert not list(tmp_path.iterdir())


def test_failed_target_build_discards_private_candidate(tmp_path):
    payload = _payload("door")
    payload["zones"][1]["transform"]["scale"] = {"x": 1, "y": 0, "z": 1}
    with pytest.raises(ValueError, match="positive scale"):
        build(tmp_path, payload)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("case", live.CASES)
async def test_worker_replay(tmp_path, worker_socket, case):
    async def simulate(command, project, env, log):
        observer = project / "scripts/bot_player/bot_player.gd"
        assert observer.read_bytes() == Path(live.__file__).with_suffix(".gd").read_bytes()
        assert (project / "scenes/zone_cellar.tscn").is_file() == (case != "resource")
        scenario = json.loads((project.parent / "scenario.json").read_bytes())
        assert scenario["cycles"] == (10 if case == "loop" else 1)
        log.write_bytes((EVIDENCE / case / ("import.log" if "--import" in command else "bot.log")).read_bytes())
        return 0

    worker_socket.side_effect = simulate
    report = await live.run_change(tmp_path, case)
    live.check_change(report, case)
    assert worker_socket.await_count == 2
    (pristine,) = tmp_path.glob("candidate-*/godot_project")
    assert (pristine / "scenes/zone_cellar.tscn").is_file()
    assert not (pristine / "scripts/bot_player").exists()


@pytest.mark.parametrize(
    ("case", "path", "incorrect"),
    [
        ("loop", ("steps", 0, "actor"), "player"),
        ("loop", ("steps", 1, "inventory"), {}),
        ("loop", ("steps", 4, "floor"), False),
        ("loop", ("steps", 7, "duplicate"), "pending"),
        ("loop", ("steps", 8, "released"), False),
        ("loop", ("steps", 11, "gap_us"), 0),
        ("loop", ("steps", 12, "duration_us"), 0),
        ("loop", ("steps", 16, "position"), [0, 0, 0]),
        ("loop", ("steps", 18, "views"), False),
        ("loop", ("steps", 19, "cleanup"), False),
        ("loop", ("changes", 10, 2), False),
        ("loop", ("counts", "cafe", "handlers", "module_request_mode_3d"), 2),
        ("loop", ("counts", "cellar", "orphans"), 1),
        ("loop", ("blind_frames",), 1),
        ("loop", ("final", "applied_operations"), {}),
        ("loop", ("requests",), [["counter", "player_0"]]),
        ("resource", ("steps", 0, "camera"), False),
        ("resource", ("steps", 0, "rollback"), False),
        ("resource", ("recovered_walk",), 0),
        ("install", ("steps", 0, "reason"), "resource"),
    ],
)
def test_incomplete_or_contradictory_evidence_fails(case, path, incorrect):
    lines = (EVIDENCE / case / "bot.log").read_text().splitlines()
    (report,) = (json.loads(line[4:]) for line in lines if line.startswith("H09 "))
    field = report
    for key in path[:-1]:
        field = field[key]
    field[path[-1]] = incorrect
    with pytest.raises(AssertionError):
        live.check_change(report, case)
