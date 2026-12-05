"""Run explicitly with make golden-games. Each parameter is one IR in the pass rate."""

import os
import shutil
import tempfile
from pathlib import Path

import pytest
from PIL import Image

from backend.agents.playtester import AIPlaytesterAgent
from backend.core import paths


GODOT = (shutil.which(os.environ["GODOT_HEADLESS_PATH"]) if "GODOT_HEADLESS_PATH" in os.environ
         else shutil.which("godot") or shutil.which("godot4"))


@pytest.fixture
def golden_root():
    artifacts = Path(os.environ.get("GOLDEN_ARTIFACTS", paths.REPO_ROOT / "workspace/golden-games"))
    artifacts.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix="run-", dir=artifacts)).resolve()


@pytest.mark.skipif(GODOT is None, reason="Set GODOT_HEADLESS_PATH to a Godot 4 executable")
async def test_bot_finishes_golden_level(golden_game):
    _, project, config = golden_game
    report = await AIPlaytesterAgent(godot_headless_path=GODOT).execute(config)
    result = project.parent / "report.json"
    result.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    print(f"Rooms visited {report.rooms_visited}, stability {report.stability_score:g}/100, report {result}")
    print("Screenshots:", *report.screenshots)
    assert not report.crashed and not report.timed_out, report.log_output
    assert report.scene == "res://scenes/levels/main_level.tscn", report.error_message
    assert report.actions_executed == config.scenario and report.frames_rendered == config.max_frames
    assert report.rooms_visited == config.room_route and report.reached_end_point
    assert report.player_displacement > 0 and report.player_deaths == 0
    final_frame = f"frame-{config.max_frames}.png"
    screenshots = {Path(p).name: Path(p) for p in report.screenshots}
    assert final_frame in screenshots, "Viewport PNG required. Install Xvfb, xvfb-run and xauth."
    with Image.open(screenshots[final_frame]) as image:
        assert image.format == "PNG" and image.size == (960, 540)
        assert any(lo < hi for lo, hi in image.convert("RGB").getextrema()), "Blank final frame"
    assert report.success, f"{report.error_message} ({report.engine_errors} engine errors). See {result}"
