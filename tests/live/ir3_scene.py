"""Opt-in import, scene inspection and Xvfb captures through the isolated Godot worker."""

import json
import os
import shutil
from pathlib import Path

import pytest
from PIL import Image

from backend.core import paths
from backend.core.config import get_settings
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.godot_integrator import integrate_godot_project


@pytest.mark.skipif(
    not Path(get_settings().godot_worker_socket).is_socket(),
    reason="Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3+ worker with Xvfb",
)
@pytest.mark.parametrize("fixture", ["minimal", "workshop", "cafe"])
async def test_ir3_scene(fixture, tmp_path):
    payload = (paths.REPO_ROOT / f"tests/fixtures/{fixture}_ir_v3.json").read_bytes()
    project = Path(integrate_godot_project(fixture, payload, workspace_path=tmp_path))
    snapshot, output = tmp_path / "input", tmp_path / "output"
    copy_project(project, snapshot)
    observer = snapshot / "scripts/bot_player/bot_player.gd"
    observer.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), observer)

    result = await dispatch(snapshot, output, timeout=60, kind="playtest", scenario={"max_frames": 1})
    logs = "\n".join(p.read_text() for p in sorted(output.glob("*.log")))
    assert result["status"] == "ok" and "ERROR:" not in logs, (result, logs)
    assert (output / "import.log").stat().st_size and (output / "bot.log").stat().st_size
    (report,) = (json.loads(line[4:]) for line in logs.splitlines() if line.startswith("H04 "))
    zone = json.loads(payload)["start_zone_id"]
    assert report["scene"] == "res://scenes/room_3d.tscn" and report["zone"] == zone
    assert report["camera"] == f"Zone_{zone}/View/Camera3D" and report["display"] == "X11"
    assert report["player"] == f"Zone_{zone}/Player" and report["floor"] == f"Zone_{zone}/Floor"
    assert report["shape"] == "CapsuleShape3D"
    if fixture == "workshop":
        # Local (-2, 0, 1) with 1.25x scale, 30 degrees of yaw and translation (12, 2, -5).
        assert report["spawn"] == pytest.approx([10.4599365, 2, -2.6674682])
        assert report["verified_bodies"] == {
            "work-bench": "StaticBody3D",
            "work_bench": "Area3D",
            "guide": "CharacterBody3D",
        }
    elif fixture == "cafe":
        assert report["verified_bodies"] == {"map": "Area3D", "cellar_door": "Area3D"}
    with Image.open(output / "frame-1.png") as frame:
        assert frame.size == (960, 540)
        rgb = frame.convert("RGB")
        # A dark eye can project onto the exact center. Require a solid gold body
        # around that point, even on the smallest of the three projected capsules.
        x, y = report["player_pixel"]
        gold = sum(
            red > green > blue and red - blue > 80
            for row in range(y - 6, y + 7)
            for red, green, blue in (rgb.getpixel((col, row)) for col in range(x - 6, x + 7))
        )
        assert gold >= 0.75 * 13 * 13
        colors = rgb.getcolors(frame.width * frame.height)
        # Reject a clear buffer, including a flat frame with only a few noisy pixels.
        foreground = frame.width * frame.height - max(n for n, _ in colors)
        assert foreground > frame.width * frame.height // 10
    artifacts = Path(os.getenv("IR3_SCENE_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-scene")) / fixture
    shutil.copytree(output, artifacts, dirs_exist_ok=True)
    print(result["version"], report, foreground, "non-background pixels", artifacts)
