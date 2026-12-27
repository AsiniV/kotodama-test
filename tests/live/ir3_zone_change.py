"""Opt-in H09. Only the private worker snapshot receives the observer and fault injection."""

import json
import os
import shutil
from pathlib import Path
from statistics import median

import pytest
from PIL import Image, ImageChops

from backend.core import paths
from backend.core.config import get_settings
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.godot_integrator import integrate_godot_project

CASES = ("loop", "resource", "floor", "spawn", "context", "install")
FIXTURE = paths.REPO_ROOT / "tests/fixtures/door_ir_v3.json"


async def run_change(tmp_path, case):
    payload = json.loads(FIXTURE.read_bytes())
    entities = {e["entity_id"]: e for e in payload["entities"]}
    if case == "floor":
        entities["cellar_entry"]["transform"]["position"]["y"] = 1
    elif case == "spawn":
        entities["player"]["transform"]["position"] = {"x": -0.35, "y": 0, "z": 1}
    elif case == "context":
        payload["mode_graph"]["modes"][1]["ui"] = "missing_panel"

    project = Path(integrate_godot_project("door", json.dumps(payload), workspace_path=tmp_path))
    snapshot, output = tmp_path / "input", tmp_path / "output"
    copy_project(project, snapshot)
    resource = snapshot / "scenes/zone_cellar.tscn"
    if case == "resource":
        resource.unlink()
    elif case == "install":
        # A stale scene can pass geometry checks yet disagree with the session's registry.
        resource.write_text(
            resource.read_text().replace('metadata/entity_id = "player"', 'metadata/entity_id = "stale"')
        )
    observer = snapshot / "scripts/bot_player/bot_player.gd"
    observer.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), observer)
    scenario = {"max_frames": 20, "cycles": 10 if case == "loop" else 1}
    result = await dispatch(snapshot, output, timeout=60, kind="playtest", scenario=scenario)
    logs = "\n".join(p.read_text() for p in sorted(output.glob("*.log")))
    assert result["status"] == "ok" and "ERROR:" not in logs, (result, logs)
    (report,) = (json.loads(line[4:]) for line in logs.splitlines() if line.startswith("H09 "))
    return report


@pytest.mark.parametrize("case", CASES)
async def test_ir3_zone_change(tmp_path, case):
    if not Path(get_settings().godot_worker_socket).is_socket():
        pytest.skip("Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3+ worker with Xvfb")
    report = await run_change(tmp_path, case)
    check_change(report, case)
    print("H09", case, "median/max (ms)", end=" ")
    for field in ("duration_us", "first_draw_us", "gap_us"):
        values = [step[field] / 1000 for step in report["steps"]]
        print(f"{field[:-3]}={median(values):.3f}/{max(values):.3f}", end=" ")
    print()
    output = tmp_path / "output"
    with Image.open(output / "frame-1.png") as first, Image.open(output / "frame-20.png") as last:
        assert first.size == last.size == (960, 540)
        before, after = first.convert("RGB"), last.convert("RGB")
        assert all(frame.getcolors(16) is None for frame in (before, after))
        # The loop captures two different rooms. Failures must keep the original frame intact.
        changed = ImageChops.difference(before, after).getbbox() is not None
        assert changed == (case == "loop")
    artifacts = Path(os.getenv("IR3_ZONE_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-zone-change"))
    shutil.copytree(output, artifacts / case, dirs_exist_ok=True)


def check_change(report, case):
    loop = case == "loop"
    assert report["scene"] == "res://scenes/room_3d.tscn"
    assert report["blind_frames"] == 0
    assert (report["locked"], report["far"]) == ("unavailable", "out_of_reach")
    assert report["loads"] == ["cafe"] + (["cellar", "cafe"] * 10 if loop else [])
    assert report["changes"] == ([["walk", "explore", True], ["explore", "walk", True]] * 10 if loop else [])
    actor, token, operation = "player_0", "cafe_pass", "grant_token:counter:cafe_pass:1"
    assert report["requests"] == [["counter", actor]] * (11 if loop else 1)
    assert report["grants"] == [["counter", actor, "grant_token", token, operation]]
    state = report["final"]
    assert state["world_id"] == "door" and state["player_id"] == actor
    assert state["entities"][actor] == {"zone_id": "cafe", "inventory": {token: 1}}
    assert state["flags"] == {"counter": True}
    assert state["applied_operations"] == {
        operation: {"actor_id": actor, "owner_id": "counter", "action": "grant_token", "token_id": token}
    }
    assert state["zone_snapshot"]["zone_id"] == "cafe"
    assert set(state["zone_snapshot"]["positions"]) == {"cafe_entry", "door", "counter", actor}
    if loop:
        assert state["inactive_zones"] == {
            "cellar": {"cellar_entry": [-1, 0, 1], "stairs": [-1, 0, 1], "player": [2, 0, -1]}
        }
    else:
        assert state["inactive_zones"] == {} and report["recovered_walk"] > 0

    assert set(report["counts"]) == ({"cafe", "cellar"} if loop else {"cafe"})
    for counts in report["counts"].values():
        assert counts["orphans"] == 0
        for signal in (
            "module_request_mode_3d",
            "module_install_zone_3d",
            "module_move_input_3d",
            "module_mode_action_3d",
        ):
            assert counts["handlers"][signal] == 1
    assert len(report["steps"]) == (20 if loop else 1)
    for index, step in enumerate(report["steps"]):
        outbound = index % 2 == 0
        cellar = outbound and loop
        assert [step["from"], step["to"]] == (["cafe", "cellar"] if outbound else ["cellar", "cafe"])
        assert step["reason"] == ("ok" if loop else case), step
        assert step["zone"] == step["state_zone"] == ("cellar" if cellar else "cafe")
        assert step["duplicate"] == step["reentrant"] == "inactive"
        assert step["actor"] == actor and step["inventory"] == {token: 1} and step["hud"] == "Tokens: 1"
        assert step["visible"] is not cellar and step["mode_ui"] == ("Map" if cellar else "")
        assert step["projection"] == (1 if cellar else 0)
        assert 0 < step["duration_us"] <= step["first_draw_us"] and step["gap_us"] > 0
        for key in ("views", "cleanup", "floor", "camera", "released" if loop else "rollback"):
            assert step[key] is True, (index, key)
        if loop:
            assert step["position"] == pytest.approx([-1, 0, 1] if cellar else [0, 0, 0], abs=0.002)
        if cellar:
            assert step["walk"] > 0
