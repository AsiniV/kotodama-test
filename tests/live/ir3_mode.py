"""Opt-in H08 acceptance via the v3 integrator, isolated worker and real Godot input."""

import json
import os
import shutil
from pathlib import Path

import pytest
from PIL import Image, ImageChops

from backend.core import paths
from backend.core.config import get_settings
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.godot_integrator import integrate_godot_project


async def run_mode(tmp_path):
    payload = (paths.REPO_ROOT / "tests/fixtures/mode_ir_v3.json").read_bytes()
    project = Path(integrate_godot_project("mode", payload, workspace_path=tmp_path))
    snapshot, output = tmp_path / "input", tmp_path / "output"
    copy_project(project, snapshot)
    observer = snapshot / "scripts/bot_player/bot_player.gd"
    observer.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), observer)
    result = await dispatch(snapshot, output, timeout=60, kind="playtest", scenario={"max_frames": 20})
    logs = "\n".join(p.read_text() for p in sorted(output.glob("*.log")))
    assert result["status"] == "ok" and "ERROR:" not in logs, (result, logs)
    (report,) = (json.loads(line[4:]) for line in logs.splitlines() if line.startswith("H08 "))
    return report


def check_mode(report):
    assert report["scene"] == "res://scenes/room_3d.tscn"
    for key in ("paused", "resumed", "rollback", "overview_restored", "world_unchanged"):
        assert report[key] is True, key
    for key, reason in (
        ("locked", "unavailable"),
        ("wrong_action", "unavailable"),
        ("unknown", "unknown_mode"),
        ("failed", "prepare_failed"),
        ("menu", "inactive"),
        ("paused_request", "inactive"),
        ("reentrant", "inactive"),
    ):
        assert report[key] == {"ok": False, "reason": reason}, key
    assert report["pause_events"] == 0 and report["menu_events"] == 2
    for key in ("pause_drift", "held_drift", "follow_error"):
        assert report[key] == pytest.approx(0, abs=0.001), key
    assert report["walk"] > 0.1
    for key in ("reverse_walk", "fresh_walk"):
        assert report[key] == pytest.approx(0.1, abs=0.001), key

    def check_view(sample, direct, count):
        for key in ("room", "camera", "router", "bindings"):
            assert sample[key] is True, (key, sample)
        assert sample["state"] == "PLAYING" and sample["events"] == count
        assert sample["projection"] == (0 if direct else 1)
        assert sample["ui"] == ("Click to attack" if direct else "Map   ·   Click to select")
        assert sample["tokens"] is direct

    check_view(report["initial"], False, 0)
    check_view(report["after_failure"], False, 2)
    assert len(report["steps"]) == 20
    assert report["changes"] == [["overview", "direct"], ["direct", "overview"]] * 10
    select = ["overview", "select", 460, 270]
    attack = ["direct", "attack", 460, 270]
    assert report["actions"] == [select, select] + [attack, select] * 10
    for index, sample in enumerate(report["steps"], 1):
        check_view(sample, bool(index % 2), 2 + index)


async def test_ir3_mode(tmp_path):
    if not Path(get_settings().godot_worker_socket).is_socket():
        pytest.skip("Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3+ worker with Xvfb")
    report = await run_mode(tmp_path)
    print("H08", json.dumps(report, sort_keys=True))
    check_mode(report)
    output = tmp_path / "output"
    with Image.open(output / "frame-1.png") as follow, Image.open(output / "frame-20.png") as overview:
        assert overview.size == follow.size == (960, 540)
        diff = ImageChops.difference(overview.convert("RGB"), follow.convert("RGB"))
        assert diff.crop((240, 100, 720, 440)).getbbox() is not None
    artifacts = Path(os.getenv("IR3_MODE_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-mode"))
    shutil.copytree(output, artifacts, dirs_exist_ok=True)
