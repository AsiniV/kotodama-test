"""Opt-in H06 acceptance through the versioned integrator, worker and real input map."""

import json
import math
import os
import shutil
from pathlib import Path

import pytest
from PIL import Image, ImageChops

from backend.core import paths
from backend.core.config import get_settings
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.godot_integrator import integrate_godot_project


def configuration(case):
    name = "kiosk" if case in ("kiosk", "nearest") else "counter"
    world = json.loads((paths.REPO_ROOT / f"tests/fixtures/{name}_ir_v3.json").read_bytes())
    if case == "nearest":
        # A closer owner wins even when its ID sorts last.
        world["entities"][1]["transform"]["position"]["z"] = -0.25
    elif case == "repeatable":
        world["entities"][0]["components"]["interactable"]["one_shot"] = False
    elif case == "disabled":
        world["mode_graph"]["modes"][0]["allowed_actions"].remove("interact")
    return world


async def run_interact(tmp_path, case):
    project = Path(integrate_godot_project(case, json.dumps(configuration(case)), workspace_path=tmp_path))
    snapshot, output = tmp_path / "input", tmp_path / "output"
    copy_project(project, snapshot)
    observer = snapshot / "scripts/bot_player/bot_player.gd"
    observer.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), observer)
    result = await dispatch(snapshot, output, timeout=60, kind="playtest", scenario={"max_frames": 180})
    logs = "\n".join((output / name).read_text() for name in ("import.log", "bot.log"))
    assert result["status"] == "ok" and "ERROR:" not in logs, (result, logs)
    (report,) = (json.loads(line[4:]) for line in logs.splitlines() if line.startswith("H06 "))
    return report


def check_interact(case, report):
    assert report["scene"] == "res://scenes/room_3d.tscn"
    if case in ("kiosk", "nearest"):
        actor = "player_0"
        owner, token = ("desk-7", "ferry-ticket") if case == "kiosk" else ("player", "other")
        offset = 0.25 if case == "nearest" else 0
        distances = {"desk-7": math.hypot(1.2 + offset, 0.5), "player": 1.3}
        edge = {"desk-7": math.hypot(1.8 + offset, 0.5), "player": math.hypot(1.8, 0.5)}
    else:
        actor, owner, token = "player", "counter", "cafe_pass"
        distances = {"counter": 1.2}
        edge = {"counter": 1.8}
    assert report["actor"] == actor
    assert report["far"] == {"hud": "Tokens: 0", "events": 0, "grants": 0, "overlaps": {}}
    count = 0
    for stage, overlaps in (
        ("edge", edge),
        ("before", distances),
        ("after", distances),
        ("repeat", distances),
        ("exited", {}),
        ("reentry", distances),
    ):
        if stage in ("after", "repeat", "reentry") and case != "disabled":
            count = count + 1 if case == "repeatable" else 1
        state = report[stage]
        assert state["overlaps"] == pytest.approx(overlaps, abs=0.002)
        assert state["events"] == state["grants"] == count
        assert state["hud"] == f"Tokens: {count}"
    assert report["sources"] == report["owners"] == [owner] * count
    assert report["grants"] == [
        [owner, actor, "grant_token", token, f"grant_token:{owner}:{token}:{index + 1}"] for index in range(count)
    ]


@pytest.mark.parametrize("case", ["counter", "kiosk", "nearest", "repeatable", "disabled"])
async def test_ir3_interact(tmp_path, case):
    if not Path(get_settings().godot_worker_socket).is_socket():
        pytest.skip("Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3+ worker with Xvfb")
    report = await run_interact(tmp_path, case)
    print("H06", case, json.dumps(report, sort_keys=True))
    check_interact(case, report)
    output = tmp_path / "output"
    with Image.open(output / "frame-1.png") as before, Image.open(output / "frame-180.png") as after:
        assert before.size == after.size == (960, 540)
        region = (20, 12, 180, 62)
        change = ImageChops.difference(before.crop(region).convert("RGB"), after.crop(region).convert("RGB"))
        assert (change.getbbox() is not None) == (case != "disabled")
    artifacts = Path(os.getenv("IR3_INTERACT_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-interact"))
    shutil.copytree(output, artifacts / case, dirs_exist_ok=True)
