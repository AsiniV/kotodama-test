"""Opt-in runtime evidence from the same HTTP route, using the real Godot bot."""
import json
from pathlib import Path

import pytest

from backend.core.config import get_settings


@pytest.fixture
def web_cli(monkeypatch):
    """Override the ownership fixture's offline CLI. Use the actual Compose worker."""
    from backend.services import export_service

    monkeypatch.setattr(export_service, "_export_service", export_service.GodotExportService())


@pytest.mark.skipif(not Path(get_settings().godot_worker_socket).is_socket(),
                    reason="Set GODOT_WORKER_SOCKET to a running Compose worker")
@pytest.mark.parametrize("omissions", [0, 1], ids=["first-pass", "l10n-repair"])
async def test_start_opens_generated_main_scene(start_generation, monkeypatch, omissions, audio_http):
    monkeypatch.setattr(get_settings(), "llm_vlm_base_url", "")
    state = await start_generation(omissions=omissions)
    assert state["ir_repair_attempts"] == omissions
    assert state["game_ir_validation"]["ok"]
    table = json.loads((Path(state["godot_project_path"]) / "data/localization.json").read_bytes())
    assert table["entries"]["en"] == {"read_gate": "Open the gate"}
    report = state["playtest_report"]
    assert report is not None, state["error_message"]
    print(report.model_dump_json(exclude={"log_output"}, indent=2))
    assert state["success"] and report.success, report.log_output
    assert report.scene == "res://scenes/levels/main_level.tscn"
    assert report.engine_errors == report.module_errors == 0
    assert report.frames_rendered == 900 and report.player_displacement > 0
    print(json.dumps({
        "ir_repair_attempts": state["ir_repair_attempts"],
        "validation_ok": state["game_ir_validation"]["ok"],
        "localization_table": table,
        "engine_errors": report.engine_errors, "module_errors": report.module_errors,
    }))
    bot_log = Path(report.log_paths[-1]).read_text()
    assert "Godot Engine v4." in bot_log and "BotPlayer:report " in bot_log
    print(next(line for line in bot_log.splitlines() if "Godot Engine v4." in line))
