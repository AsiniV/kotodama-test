"""Explicit Godot smoke test of the runner on the integrated golden project."""
import os
import shutil
from pathlib import Path

import pytest
from PIL import Image

from backend.agents.playtester import AIPlaytesterAgent
from backend.core import paths
from backend.schemas.agent_schemas import GameIR, PlaytestConfig
from backend.services.godot_integrator import integrate_godot_project

GODOT = shutil.which(os.environ.get("GODOT_HEADLESS_PATH", "godot"))


@pytest.mark.skipif(GODOT is None, reason="Set GODOT_HEADLESS_PATH to a Godot 4 executable")
async def test_golden_playtest(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")
    ir = GameIR.model_validate_json((paths.REPO_ROOT / "tests/fixtures/golden_ir.json").read_bytes())
    project = Path(integrate_godot_project("golden", ir))
    config = PlaytestConfig(workspace_path=str(project.parent), max_frames=60)

    report = await AIPlaytesterAgent(godot_headless_path=GODOT).execute(config)
    print(report.model_dump_json(exclude={"log_output"}, indent=2))
    assert not report.crashed and not report.timed_out, report.log_output
    assert report.scene == "res://scenes/levels/main_level.tscn", report.log_output
    assert report.actions_executed == config.scenario
    assert report.frames_rendered == config.max_frames and report.fps_avg >= report.fps_min > 0
    assert report.player_displacement > 0
    import_log, bot_log = map(Path, report.log_paths)
    assert "Godot Engine" in import_log.read_text()
    assert "BotPlayer:report " in bot_log.read_text()
    assert not (project / ".godot").exists()
    if all(shutil.which(tool) for tool in ("Xvfb", "xvfb-run", "xauth")):
        pngs = list(map(Path, report.screenshots))
        assert [p.name for p in pngs] == ["frame-1.png", "frame-60.png"]
        for png in pngs:
            with Image.open(png) as image:
                assert image.format == "PNG" and image.size == (960, 540)
                assert any(low < high for low, high in image.getextrema())
    else:
        assert not report.screenshots
        assert "screenshots unavailable" in bot_log.read_text()
