"""Opt-in H24. Run real input and physics only in the isolated worker."""

import json
import os
import shutil
from pathlib import Path

import pytest
from PIL import Image

from backend.agents.playtester import BOT_SCRIPT
from backend.core import paths
from backend.core.config import get_settings
from backend.schemas.agent_schemas import GamePlan3D, Vector3
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3.route import ERROR
from backend.services.ir3_planner import assemble_game_ir_v3

FIXTURE = paths.REPO_ROOT / "tests/fixtures/build_plan_v3.json"


async def run_build(tmp_path, yaw=0):
    ir = assemble_game_ir_v3(GamePlan3D.model_validate_json(FIXTURE.read_bytes()))
    if yaw:
        workshop = next(z for z in ir.zones if z.zone_id == ir.start_zone_id)
        workshop.transform.position = Vector3(x=12, y=2, z=-5)
        workshop.transform.rotation_degrees.y = yaw
    project = Path(integrate_godot_project("workshop", ir.model_dump_json(), workspace_path=tmp_path))
    snapshot, output = tmp_path / "input", tmp_path / "output"
    copy_project(project, snapshot)
    driver = snapshot / BOT_SCRIPT
    driver.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), driver)
    result = await dispatch(snapshot, output, timeout=40, kind="playtest", scenario={"max_frames": 2})
    logs = [(output / name).read_text() for name in ("import.log", "bot.log")]
    assert result["status"] == "ok" and all(log and not ERROR.search(log) for log in logs), (result, logs)
    (report,) = (json.loads(line[4:]) for line in logs[1].splitlines() if line.startswith("H24 "))
    return report


@pytest.mark.parametrize("yaw", [0, 30])
async def test_ir3_build(tmp_path, yaw):
    if not Path(get_settings().godot_worker_socket).is_socket():
        pytest.skip("Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3+ worker with Xvfb for real placement")
    report = await run_build(tmp_path, yaw)
    print("H24", json.dumps(report, sort_keys=True))
    assert report["yaw"] == yaw
    check_build(report)
    for frame in (1, 2):
        with Image.open(tmp_path / "output" / f"frame-{frame}.png") as image:
            assert image.size == (960, 540)
    artifacts = Path(os.getenv("IR3_BUILD_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-build"))
    shutil.copytree(tmp_path / "output", artifacts / "yaw" if yaw else artifacts, dirs_exist_ok=True)


def check_build(r):
    assert r["scene"] == "res://scenes/room_3d.tscn" and r["display"] == "X11"
    assert r["walk"] == ["inactive", 10] and r["hud"] == [5, False] and r["cancelled"] == 5
    assert r["exit"][0] is False and "coins  0" in r["exit"][1]
    assert r["receipts"] == [
        ["ok", 5], ["occupied", 5], ["occupied", 5], ["wall", 5], ["outside", 5],
        ["blocked", 5], ["blocked", 5], ["blocked", 5], ["support", 5], ["ok", 0], ["funds", 0],
    ]
    for key, pose, coins in (
        ("initial", [2, 0, -2.5, 0], 10),
        ("rotated", [2.5, 0, -2, 90], 10),
        ("support_before", [2.5, 0, 2, 90], 5),
        ("second", [-2, 0, 2.5, 0], 5),
    ):
        preview = r[key]
        assert preview["visible"] and preview["meshes"] > 0 and preview["pose"] == pose
        assert preview["coins"] == coins and f"Wallet {coins}" in preview["text"]
        assert "Cost 5 coins" in preview["text"] and "Ready" in preview["text"]
        assert f"{pose[-1]}°" in preview["text"]
    reasons = {
        "same": "Occupied", "partial": "Occupied", "wall": "Wall clearance", "outside": "Outside workshop",
        "crate": "Obstructed", "door": "Obstructed", "player": "Obstructed",
        "support": "Missing support", "funds": "Insufficient funds",
    }
    assert r["rejections"].keys() == reasons.keys()
    for case, reason in reasons.items():
        row = r["rejections"][case]
        assert row["unchanged"] and row["visible"] and reason in row["text"]
        assert (row["coins"], row["count"]) == ((0, 2) if case == "funds" else (5, 1))
    assert r["rejections"]["same"]["pose"] == r["rotated"]["pose"]
    assert r["rejections"]["partial"]["pose"] == [2.5, 0, -1, 90]
    assert r["rejections"]["wall"]["pose"][0] == 4.5
    assert r["rejections"]["support"]["pose"] == r["support_before"]["pose"]
    ids = ["build:workbench:workshop:2:-3", "build:workbench:workshop:-3:2"]
    assert r["commits"] == [[ids[0], 5, 1, "inactive"], [ids[1], 0, 2, "inactive"]]
    for n, key in enumerate(("once", "twice"), 1):
        row = r[key]
        assert row["same"] and row["coins"] == 10 - n * 5 and row["zone"] == "workshop"
        assert set(row["journal"]) == set(ids[:n]) and len(row["bodies"]) == n
        for body, uid, preview in zip(row["bodies"], ids[:n], ("rotated", "second")[:n], strict=True):
            assert body["id"] == uid and body["solid"] and body["box"] and body["meshes"] > 0
            assert body["pose"] == r[preview]["pose"]
            x, _, z, yaw = body["pose"]
            assert row["journal"][uid] == {
                "action": "build", "actor_id": "player", "instance_id": uid, "object_id": "workbench",
                "zone_id": "workshop", "x": x, "z": z, "turn": yaw // 90,
            }
    assert r["zones"] == ["yard", "workshop"]
    assert r["away"] == {**r["twice"], "zone": "yard", "bodies": []}
    assert r["returned"] == r["loaded"] == r["twice"]
