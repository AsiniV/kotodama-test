"""Opt-in H21. Play the planner's assembled room in a real, resizable worker window."""

import json
import os
import shutil
from pathlib import Path

import pytest
from PIL import Image

from backend.agents.playtester import BOT_SCRIPT
from backend.core import paths
from backend.core.config import get_settings
from backend.schemas.agent_schemas import GamePlan3D
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3.route import ERROR
from backend.services.ir3_planner import assemble_game_ir_v3

FIXTURE = paths.REPO_ROOT / "tests/fixtures/selection_plan_v3.json"
WINDOWS = [[960, 540], [1000, 750]]
ALLIES = ["archer", "guard", "scout"]


async def run_selection(tmp_path):
    ir = assemble_game_ir_v3(GamePlan3D.model_validate_json(FIXTURE.read_bytes()))
    project = Path(integrate_godot_project("selection", ir.model_dump_json(), workspace_path=tmp_path))
    snapshot, output = tmp_path / "input", tmp_path / "output"
    copy_project(project, snapshot)
    driver = snapshot / BOT_SCRIPT
    driver.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), driver)
    result = await dispatch(snapshot, output, timeout=60, kind="playtest", scenario={"max_frames": 2})
    logs = [(output / name).read_text() for name in ("import.log", "bot.log")]
    assert result["status"] == "ok" and all(log and not ERROR.search(log) for log in logs), (result, logs)
    (report,) = (json.loads(line[4:]) for line in logs[1].splitlines() if line.startswith("H21 "))
    return report


def check_selection(r):
    assert r["scene"] == "res://scenes/room_3d.tscn" and r["display"] == "X11"
    assert r["modes"] == [["walk", "rts"], ["rts", "walk"]] * 2
    assert r["actions"] == [] and r["orders"] == 0
    assert len(r["windows"]) == 2
    for sample, size in zip(r["windows"], WINDOWS, strict=True):
        assert sample["viewport"] == sample["window"] == size
        assert sample["top"] and sample["projection"] == 1
        assert sample["visible"] and "RTS" in sample["hud"] and sample["pan"] > 0
        assert 0 < sample["zoom_in"] < sample["start_size"]
        assert sample["zoom_out"] == pytest.approx(sample["start_size"])
        assert sample["behind"] and sample["covered"]
        assert sample["inside"] == ["archer", "foe", "guard", "player", "rear", "scout", "visitor", "watch"]
        assert sample["one"] == ["archer"] and sample["enemy"] == []
        assert sample["pair"] == ["archer", "scout"]
        assert sample["ui_changes"] == 0 and sample["after_ui_size"] == sample["zoom_in"]
        assert sample["guard"] == sample["after_ui"] == sample["after_pause"] == ["guard"]
        assert sample["box"] == ALLIES
    first, second = r["windows"]
    assert first["archer"] != second["archer"] and first["panel"] != second["panel"]
    assert first["rebound"] and first["after_rebind"] == ALLIES and first["hidden"] == ["guard", "scout"]
    assert r["cleared"] == r["reopened"] == r["changes"][-1] == []
    assert r["returned"] and r["bindings"] and r["hud"] and r["reset"]
    assert r["outside"]
    assert r["drift"] == pytest.approx(0, abs=0.001)
    assert r["walk"] == pytest.approx(0.1, abs=0.001)


async def test_ir3_selection(tmp_path):
    if not Path(get_settings().godot_worker_socket).is_socket():
        pytest.skip("Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3+ worker with Xvfb")
    report = await run_selection(tmp_path)
    print("H21", json.dumps(report, sort_keys=True))
    check_selection(report)
    for frame, size in enumerate(WINDOWS, 1):
        with Image.open(tmp_path / "output" / f"frame-{frame}.png") as image:
            assert list(image.size) == size
    artifacts = Path(os.getenv("IR3_SELECTION_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-selection"))
    shutil.copytree(tmp_path / "output", artifacts, dirs_exist_ok=True)
