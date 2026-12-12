"""Run explicitly with make golden-games. Each parameter is one IR in the pass rate."""

import os
import shutil
import tempfile
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageChops

from backend.agents.playtester import AIPlaytesterAgent
from backend.core import paths


GODOT = (shutil.which(os.environ["GODOT_HEADLESS_PATH"]) if "GODOT_HEADLESS_PATH" in os.environ
         else shutil.which("godot") or shutil.which("godot4"))


@pytest.fixture
def golden_root():
    artifacts = Path(os.environ.get("GOLDEN_ARTIFACTS", paths.REPO_ROOT / "workspace/golden-games"))
    artifacts.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix="run-", dir=artifacts)).resolve()


def _hero_position(frame):
    """Find the gold hood above the cyan scarf in the actual 960x540 viewport."""
    assert frame.format == "PNG" and frame.size == (960, 540)
    pixels = np.asarray(frame.convert("RGB"), dtype=np.int16)

    def region(color, minimum):
        y, x = np.where((np.abs(pixels - color) <= 12).all(axis=2))
        assert x.size >= minimum, f"Missing hero color {color} in {frame.filename}"
        assert np.ptp(x) < 32 and np.ptp(y) < 32, "Expected a single 32px hero"
        return int(x.min()), int(y.min())

    # Allow for subpixel filtering along the edges of the two colored regions.
    hood_x, hood_y = region((255, 215, 0), 80)
    scarf_x, scarf_y = region((0, 255, 255), 32)
    assert 2 <= hood_x - scarf_x <= 6 and 12 <= scarf_y - hood_y <= 16
    center = (scarf_x + 12, scarf_y)
    assert abs(center[0] - 480) <= 32 and abs(center[1] - 270) <= 32, "Hero outside camera deadzone"
    return center


@pytest.mark.skipif(GODOT is None, reason="Set GODOT_HEADLESS_PATH to a Godot 4 executable")
@pytest.mark.skipif(not all(shutil.which(tool) for tool in ("Xvfb", "xvfb-run", "xauth")),
                    reason="Viewport PNGs require Xvfb, xvfb-run and xauth")
async def test_bot_finishes_golden_level(golden_game):
    _, project, config = golden_game
    report = await AIPlaytesterAgent(godot_headless_path=GODOT).execute(config)
    result = project.parent / "report.json"
    result.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    print(f"Rooms visited {report.rooms_visited}, stability {report.stability_score:g}/100, report {result}")
    print("Screenshots:", *report.screenshots)
    assert not report.crashed and not report.timed_out, report.log_output
    assert report.engine_errors == report.module_errors == 0, report.log_output
    assert report.has_start_point and report.has_end_point
    assert report.scene == "res://scenes/levels/main_level.tscn", report.error_message
    assert report.actions_executed == config.scenario and report.frames_rendered == config.max_frames
    assert report.rooms_visited == config.room_route and report.reached_end_point
    assert report.player_displacement > 0 and report.player_deaths == 0
    # The viewport should travel with the hero across the level, allowing for the camera deadzone.
    assert report.camera_displacement > report.player_displacement / 2
    final_frame = f"frame-{config.max_frames}.png"
    screenshots = {Path(p).name: Path(p) for p in report.screenshots}
    assert {"frame-1.png", final_frame} <= screenshots.keys(), "Viewport PNG required. Install Xvfb, xvfb-run and xauth."
    with Image.open(screenshots["frame-1.png"]) as first, Image.open(screenshots[final_frame]) as image:
        start, end = _hero_position(first), _hero_position(image)
        print(f"Hero in viewport {start} -> {end}, world travel {report.player_displacement:.1f}px, "
              f"camera travel {report.camera_displacement:.1f}px")
        # Forest Lantern ends to the lower right, with a nonzero camera deadzone.
        assert end[0] > start[0] and end[1] > start[1]
        assert any(lo < hi for lo, hi in image.convert("RGB").getextrema()), "Blank final frame"
        assert ImageChops.difference(first.convert("RGB"), image.convert("RGB")).getbbox(), "Identical viewport frames"
    assert report.success, f"{report.error_message} ({report.engine_errors} engine errors). See {result}"
