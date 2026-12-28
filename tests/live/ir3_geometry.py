"""Opt-in Fedora run through the local Blender and Godot workers."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from backend.core import paths
from backend.core.config import get_settings
from backend.schemas.agent_schemas import GamePlan3D
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.godot_v3 import build_model_candidate
from backend.services.ir3_planner import assemble_game_ir_v3
from tests.live import ir3_blender_worker

worker = ir3_blender_worker.worker

ROOT = paths.REPO_ROOT
TOLERANCE_M = 0.002


def check_measurements(result):
    assert all(result["rejected"].values()) and len(result["rejected"]) == 3
    assert result["display"] == "X11" and result["zone"] == "workshop"
    for key, asset, body, shape, meshes, size in (
        ("table", "oak", "StaticBody3D", "Box", 5, [1.8, 0.8, 0.9]),
        ("door", "hinged", "AnimatableBody3D", "Box", 4, [1.1, 2.1, 0.12]),
        ("hero", "hero", "CharacterBody3D", "Capsule", 7, [0.7, 1.8, 0.46]),
        ("tool", "steel", "RigidBody3D", "ConvexPolygon", 2, [0.32, 0.6, 0.12]),
    ):
        model = result[key]
        assert model["glb"] == f"res://models/{asset}/model.glb"
        assert model["body"] == body and model["shape"] == shape + "Shape3D"
        assert model["shape_owners"] == model["shapes"] == 1
        assert model["nested_physics"] == 0 and not model["concave"]
        assert model["meshes"] == meshes
        assert model["local_aabb_m"] == pytest.approx(size, abs=TOLERANCE_M)
        if key != "tool":
            assert model["aabb_m"] == pytest.approx(size, abs=TOLERANCE_M)
    table, door, hero, tool = (result[k] for k in ("table", "door", "hero", "tool"))
    assert table["hit"]["point_m"] == pytest.approx([-3, 0.8, 0], abs=TOLERANCE_M)
    assert table["min_m"][1] == pytest.approx(0, abs=TOLERANCE_M)
    assert hero["on_floor"] and hero["boot_y_m"] == pytest.approx([0, 0], abs=TOLERANCE_M)
    assert hero["visor_m"] == pytest.approx([0, 1.566, 0.207], abs=TOLERANCE_M)  # -Z after 180° yaw
    assert hero["hit"]["point_m"] == pytest.approx([0.35, 0.9, 0], abs=TOLERANCE_M)
    assert door["hinge_m"] == pytest.approx([3, 1.05, 0], abs=TOLERANCE_M)
    assert door["max_drift_m"] <= TOLERANCE_M and door["cleared"]
    assert door["closed_edge_m"] == pytest.approx([4.1, 1.05, 0], abs=TOLERANCE_M)
    assert door["open_edge_m"] == pytest.approx([3, 1.05, -1.1], abs=TOLERANCE_M)
    assert door["open_aabb_m"] == pytest.approx([0.12, 2.1, 1.1], abs=TOLERANCE_M)
    assert door["closed_hit"]["point_m"] == pytest.approx([3.85, 1, 0.06], abs=TOLERANCE_M)
    assert door["open_hit"]["point_m"] == pytest.approx([3.06, 1, -0.85], abs=TOLERANCE_M)
    assert tool["local_min_m"] == pytest.approx([-0.16, -0.15, -0.06], abs=TOLERANCE_M)
    assert tool["hit"]["shape_index"] == 0 and tool["rise_m"] > 0.05


@pytest.mark.skipif(
    not Path(get_settings().godot_worker_socket).is_socket(),
    reason="Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3 worker with Xvfb",
)
async def test_geometry(worker, tmp_path):
    plan = GamePlan3D.model_validate_json((ROOT / "tests/fixtures/geometry_plan_v3.json").read_bytes())
    project = await build_model_candidate("geometry", assemble_game_ir_v3(plan), workspace_path=tmp_path)
    # Compare pre-import metric bounds with Godot's vertex measurements below.
    bounds = {}
    for model in sorted(project.glob("models/*/model.glb")):
        info = subprocess.check_output(["assimp", "info", model], text=True, timeout=10)
        low, high = re.findall(r"^(?:Minimum|Maximum) point\s+\(([^)]+)\)", info, re.M)
        bounds[model.parent.name] = [list(map(float, text.split())) for text in (low, high)]
    snapshot, output = tmp_path / "input", tmp_path / "output"
    copy_project(project, snapshot)
    observer = snapshot / "scripts/bot_player/bot_player.gd"
    observer.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), observer)
    response = await dispatch(snapshot, output, timeout=60, kind="playtest", scenario={"max_frames": 2})
    logs = "\n".join((output / name).read_text() for name in ("import.log", "bot.log"))
    print(logs)
    assert response["status"] == "ok" and response["version"].startswith("4.3.") and "ERROR:" not in logs
    result, = (json.loads(line[4:]) for line in logs.splitlines() if line.startswith("H30 "))
    check_measurements(result)
    for key in ("table", "door", "hero", "tool"):
        data = result[key]
        low, high = bounds[Path(data["glb"]).parent.name]
        assert low == pytest.approx(data["local_min_m"], abs=TOLERANCE_M)
        assert [b - a for a, b in zip(low, high, strict=True)] == pytest.approx(data["local_aabb_m"], abs=TOLERANCE_M)
    result.update(godot=response["version"], tolerance_m=TOLERANCE_M, assimp_bounds_m=bounds,
                  blender=[json.loads(p.read_bytes()) for p in sorted(project.glob("models/*/report.json"))])
    for name in ("frame-1.png", "frame-2.png"):
        with Image.open(output / name) as frame:
            assert frame.size == (960, 540) and len(frame.getcolors(frame.width * frame.height)) > 100
    (output / "measurements.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    shutil.copytree(output, os.getenv("IR3_GEOMETRY_ARTIFACTS", ROOT / "workspace/ir3-geometry"), dirs_exist_ok=True)
