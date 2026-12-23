"""Opt-in walk measurements from the assembled main scene in the isolated worker."""

import json
import math
import os
import shutil
from pathlib import Path

import pytest

from backend.core import paths
from backend.core.config import get_settings
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.godot_integrator import integrate_godot_project


async def run_walk(tmp_path):
    payload = (paths.REPO_ROOT / "tests/fixtures/minimal_ir_v3.json").read_bytes()
    project = Path(integrate_godot_project("walk", payload, workspace_path=tmp_path))
    snapshot, output = tmp_path / "input", tmp_path / "output"
    copy_project(project, snapshot)
    observer = snapshot / "scripts/bot_player/bot_player.gd"
    observer.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), observer)

    result = await dispatch(snapshot, output, timeout=60, kind="playtest", scenario={"max_frames": 360})
    logs = "\n".join(p.read_text() for p in sorted(output.glob("*.log")))
    assert result["status"] == "ok" and "ERROR:" not in logs, (result, logs)
    assert (output / "import.log").stat().st_size and (output / "bot.log").stat().st_size
    (report,) = (json.loads(line[4:]) for line in logs.splitlines() if line.startswith("H05 "))
    return report


def check_walk(report):
    assert report["spawn_y"] == pytest.approx(0.5)
    assert abs(report["landed_y"]) < 0.002
    assert report["max_height"] < 0.002 and report["off_floor"] == 0
    distance = 3.0 * 20 / report["hz"]
    assert report["max_step"] <= 3.0 / report["hz"] + 0.001
    for leg, yaw in (("forward_22", 22), ("forward_112", 112), ("diagonal_112", 112 - 45)):
        angle = math.radians(yaw)
        expected = [-distance * math.sin(angle), -distance * math.cos(angle)]
        assert report[leg] == pytest.approx(expected, abs=0.001), leg
    assert report["late_count"] == 20
    for leg in ("ai", "aligned", "ai_first", "ai_last"):
        assert report[leg] == pytest.approx([distance, 0], abs=0.001), leg
    for leg in ("release", "expired", "invalid", "blocked"):
        assert report[leg] == pytest.approx([0, 0], abs=0.001), leg
    assert report["wall"] == "East" and report["wall_x"] == pytest.approx(5 - 0.35, abs=0.003)


async def test_ir3_walk(tmp_path):
    if not Path(get_settings().godot_worker_socket).is_socket():
        pytest.skip("Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3+ worker with Xvfb")
    report = await run_walk(tmp_path)
    print("H05", json.dumps(report, sort_keys=True))
    check_walk(report)
    artifacts = Path(os.getenv("IR3_WALK_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-walk"))
    shutil.copytree(tmp_path / "output", artifacts, dirs_exist_ok=True)
