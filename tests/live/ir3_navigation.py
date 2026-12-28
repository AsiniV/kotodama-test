"""Opt-in H16. Drive only the private worker snapshot, check physical motion independently."""

import json
import math
import os
import shutil
from pathlib import Path

import pytest

from backend.agents.playtester import BOT_SCRIPT
from backend.core import paths
from backend.core.config import get_settings
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3.route import ERROR

FIXTURE = paths.REPO_ROOT / "tests/fixtures/navigation_ir_v3.json"


async def run_navigation(tmp_path):
    project = Path(integrate_godot_project("maze", FIXTURE.read_bytes(), workspace_path=tmp_path))
    snapshot, output = tmp_path / "input", tmp_path / "output"
    copy_project(project, snapshot)
    driver = snapshot / BOT_SCRIPT
    driver.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), driver)
    result = await dispatch(snapshot, output, timeout=60, kind="playtest", scenario={"max_frames": 2400})
    logs = [(output / name).read_text() for name in ("import.log", "bot.log")]
    assert result["status"] == "ok" and all(log and not ERROR.search(log) for log in logs), (result, logs)
    (report,) = (json.loads(line[4:]) for line in logs[1].splitlines() if line.startswith("H16 "))
    return report


def check_navigation(report):
    assert report["scene"] == "res://scenes/room_3d.tscn" and report["display"] == "X11"
    assert report["speed"] == 1 and report["hz"] == 60 and report["capsule"] == pytest.approx(0.35)
    loads = report["loads"]
    assert [zone for zone, *_ in loads] == ["hall", "yard", "hall"]
    assert len({region for _, region, *_ in loads}) == 3 and len({body for _, _, body, _ in loads}) == 1
    assert report["doors"] == [["hall", "yard", "ok"], ["yard", "hall", "ok"]]
    first, island, leave, yard, back, obstacle, reset, repeat = report["legs"]
    for leg, load, reason, target, direct_hit in (
        (first, 0, "arrived", [2, 0, 0], "divider"),
        (island, 0, "unreachable", [5.5, 0, 0], "barrier"),
        (yard, 1, "arrived", [2, 0, 0], "fence"),
        (obstacle, 2, "stuck", [-3, 0, -3.5], "blocker"),
        (reset, 2, "arrived", [-3, 0, 0], ""),
        (repeat, 2, "arrived", [2, 0, 0], "divider"),
    ):
        assert leg["zone"] == loads[load][0] and leg["reason"] == reason and leg["target"] == target
        assert len(leg["paths"]) == 1  # Even though the order was repeated every physics tick.
        path = leg["paths"][0]
        assert path["iteration"] > loads[load][3] and path["regions"] == 1
        assert path["radius"] >= report["capsule"] and path["direct_hit"] == direct_hit
        assert path["floor"] and 0 <= path["on_mesh"] <= 0.1 and path["points"] >= 2
        positions = leg["positions"]
        assert leg["grounded"] and leg["airborne"] == 0 and leg["rest"] == positions[-1]
        assert all(abs(y) < 0.002 for _, y, _ in positions)
        if reason == "unreachable":
            assert path["end_error"] > 2 and positions == [first["rest"]] and "first" not in leg
            continue
        assert 0 <= path["end_error"] <= 0.1
        assert leg["start"] <= leg["first"] < leg["end"] and len(positions) == 1 + leg["end"] - leg["first"]
        assert max(map(math.dist, positions, positions[1:])) <= 3 / report["hz"] + 0.0001
        if reason == "stuck":
            assert leg["contacts"] == ["blocker"] and positions[0] == [-3, 0, 0]
            assert positions[-1][2] == pytest.approx(-0.9, abs=0.002) and math.dist(positions[-1], target) > 2
            assert len(positions) >= 60 and all(math.dist(p, positions[-1]) < 0.002 for p in positions[-60:])
            continue
        assert not leg["contacts"] and math.dist(positions[-1], target) <= 0.1

    assert reset["positions"][0] == obstacle["rest"] and repeat["positions"][0] == reset["rest"]
    for cancelled, previous in ((leave, island), (back, yard)):
        assert cancelled["reason"] == "zone_changed" and cancelled["zone"] == previous["zone"]
        assert not cancelled["paths"] and cancelled["positions"] == [previous["rest"]]

    for leg, sign in ((first, 1), (yard, -1), (repeat, 1)):
        positions = leg["positions"]
        assert math.dist(positions[0], [-3, 0, 0]) <= 0.1
        assert leg["paths"][0]["points"] > 2
        # The divider spans x = ±0.25 up to z = 2 (mirrored in the yard).
        # Each point between samples is within half a 3 m/s tick of one endpoint.
        # Reserve that much clearance in addition to the actual capsule radius.
        clearance = min(math.hypot(max(abs(x) - 0.25, 0), max(sign * z - 2, 0)) for x, _, z in positions)
        assert clearance >= report["capsule"] + 0.0251
        assert any(abs(x) <= 0.25 and 2.35 <= sign * z <= 4.65 for x, _, z in positions)
        assert all(-6.65 <= x <= 3.4 and abs(z) <= 4.65 for x, _, z in positions)


async def test_ir3_navigation(tmp_path):
    if not Path(get_settings().godot_worker_socket).is_socket():
        pytest.skip("Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3+ worker with Xvfb")
    report = await run_navigation(tmp_path)
    check_navigation(report)
    artifacts = Path(os.getenv("IR3_NAVIGATION_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-navigation"))
    shutil.copytree(tmp_path / "output", artifacts, dirs_exist_ok=True)
    for leg in report["legs"]:
        error = math.dist(leg["positions"][-1], leg["target"])
        print(leg["zone"], leg["reason"], f"error={error:.4f} m", f"paths={len(leg['paths'])}")
