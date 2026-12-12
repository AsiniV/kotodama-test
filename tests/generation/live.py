"""Opt-in runtime evidence from the same HTTP route, using the real Godot bot."""
import os
import shutil
from pathlib import Path

import pytest

from backend.core.config import get_settings

GODOT = shutil.which(os.environ.get("GODOT_HEADLESS_PATH", "godot"))


@pytest.mark.skipif(GODOT is None, reason="Set GODOT_HEADLESS_PATH to a Godot 4 executable")
async def test_start_opens_generated_main_scene(start_generation, monkeypatch):
    monkeypatch.setattr(get_settings(), "godot_headless_path", GODOT)
    monkeypatch.setattr(get_settings(), "llm_vlm_base_url", "")
    state = await start_generation()
    report = state["playtest_report"]
    assert report is not None, state["error_message"]
    print(report.model_dump_json(exclude={"log_output"}, indent=2))
    assert state["success"] and report.success, report.log_output
    assert report.scene == "res://scenes/levels/main_level.tscn"
    assert report.engine_errors == report.module_errors == 0
    assert report.frames_rendered == 900 and report.player_displacement > 0
    bot_log = Path(report.log_paths[-1]).read_text()
    assert "Godot Engine v4." in bot_log and "BotPlayer:report " in bot_log
    print(next(line for line in bot_log.splitlines() if "Godot Engine v4." in line))
