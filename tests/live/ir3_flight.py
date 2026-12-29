"""Opt-in H49. Real v3 assembly and keyboard input in the isolated Godot worker."""

import json
import math
import os
import shutil
from pathlib import Path

import pytest
from PIL import Image, ImageChops

from backend.core import paths
from backend.core.config import get_settings
from backend.schemas.agent_schemas import GamePlan3D
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.godot_integrator import integrate_godot_project
from backend.services.ir3_planner import assemble_game_ir_v3

PLAN = paths.REPO_ROOT / "tests/fixtures/flight_plan_v3.json"
CASES = ("crossing", "blocked", "locked")


async def run_flight(tmp_path, case):
    ir = assemble_game_ir_v3(GamePlan3D.model_validate_json(PLAN.read_bytes()))
    if case == "locked":
        for edge in ir.mode_graph.transitions:
            if edge.trigger_id == "reef" and edge.action == "land":
                edge.condition = False
    project = Path(integrate_godot_project("flight", ir, workspace_path=tmp_path))
    snapshot, output = tmp_path / "input", tmp_path / "output"
    copy_project(project, snapshot)
    if case == "blocked":
        # A low curb misses the center ray and the hovering capsule, but overlaps it at touchdown.
        scene = snapshot / "scenes/room_3d.tscn"
        text = scene.read_text().replace(
            '[node name="World"', '[sub_resource type="BoxShape3D" id="Curb"]\nsize = Vector3(0.12, 0.1, 0.12)\n\n'
            '[node name="World"',
        )
        scene.write_text(text + """
[node name="Curb" type="StaticBody3D" parent="Zone_sky"]
position = Vector3(4.21, 1.05, 0)

[node name="Collision" type="CollisionShape3D" parent="Zone_sky/Curb"]
shape = SubResource("Curb")
""")
    observer = snapshot / "scripts/bot_player/bot_player.gd"
    observer.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), observer)
    result = await dispatch(snapshot, output, timeout=60, kind="playtest", scenario={"max_frames": 600})
    logs = "\n".join(p.read_text() for p in sorted(output.glob("*.log")))
    assert result["status"] == "ok" and "ERROR:" not in logs, (result, logs)
    (report,) = (json.loads(line[4:]) for line in logs.splitlines() if line.startswith("H49 "))
    return report


def check_flight(report, case):
    def point(name, x, y, z):
        assert report[name] == pytest.approx([x, y, z], abs=0.003), name

    assert report["hz"] == 60 and report["started_on_floor"]
    point("start", -4, 0, 0)
    assert report["takeoff"] == report["high"] == report["no_floor"] == report["partial"] == "flight"
    assert report["max_speed"] == pytest.approx(5, abs=0.001)
    assert report["max_vertical"] == pytest.approx(3, abs=0.001)
    assert -0.002 <= report["min_y"] <= 0.002 and report["max_y"] == pytest.approx(3, abs=0.002)
    scale = 10 / 60 * 5 / math.hypot(5, 3)
    point("lift", -4, 0.5, 0)
    point("diagonal", -4 + 5 * scale / math.sqrt(2), 0.5 + 3 * scale, 5 * scale / math.sqrt(2))
    for key in ("ceiling", "hover"):
        point(key, -4, 3, 0)
    assert report["collider"] == "Wall"
    for key in ("wall", "stopped"):
        point(key, -0.60, 3, 0)
    point("gap", -0.60, 0, 0)
    point("around", -0.60, 2, 3)
    point("crossing", -0.60 + 7 / 12, 2, 3)
    x = -0.60 + 55 / 12
    point("edge", x, 1.15, 19 / 12)
    point("approach", x, 1.15, 0)
    assert report["decision"] == {"crossing": "ok", "blocked": "unsafe_pad", "locked": "unavailable"}[case]
    if case != "crossing":
        assert report["modes"] == ["walk", "flight"] and report["landing"] == "flight"
        assert not report["grounded"] and report["falls"] == []
        point("touchdown", x, 1.15, 0)
        return
    assert report["modes"] == ["walk", "flight", "walk"] and report["landing"] == "walk"
    assert report["grounded"] and report["recovered"]
    point("touchdown", x, 1, 0)
    point("walk", x, 1, 1)
    assert -3 < report["dropping"][1] < 0.9 and report["dropping"][2] > 2
    assert len(report["falls"]) == 1
    same_body, below = report["falls"][0]
    assert same_body and -3.2 < below < -3
    point("respawn", -4, 0, 0)
    point("fresh", -3.5, 0, 0)


@pytest.mark.parametrize("case", CASES)
async def test_ir3_flight(tmp_path, case):
    if not Path(get_settings().godot_worker_socket).is_socket():
        pytest.skip("Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3+ worker with Xvfb")
    report = await run_flight(tmp_path, case)
    print("H49", case, json.dumps(report, sort_keys=True))
    check_flight(report, case)
    output = tmp_path / "output"
    with Image.open(output / "frame-1.png") as first, Image.open(output / "frame-600.png") as last:
        assert first.size == last.size == (960, 540)
        assert ImageChops.difference(first.convert("RGB"), last.convert("RGB")).getbbox()
    artifacts = Path(os.getenv("IR3_FLIGHT_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-flight"))
    shutil.copytree(output, artifacts / case, dirs_exist_ok=True)
