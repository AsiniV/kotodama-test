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
@pytest.mark.parametrize(("omissions", "component_only"), [(0, False), (1, False), (0, True)],
                         ids=["first-pass", "l10n-repair", "built-in-controls"])
async def test_start_opens_generated_main_scene(start_generation, monkeypatch, omissions, component_only, audio_http):
    monkeypatch.setattr(get_settings(), "llm_vlm_base_url", "")
    state = await start_generation(omissions=omissions, component_only=component_only)
    if component_only:
        assert state["generated_files"] == [] and state["attempt_number"] == 1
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


@pytest.mark.skipif(not Path(get_settings().godot_worker_socket).is_socket(),
                    reason="Set GODOT_WORKER_SOCKET to a running Godot 4 worker for both imports")
async def test_retry_after_module_parse_failure(start_generation, signal_scripts, audio_http, monkeypatch):
    """Script the provider responses but require actual Godot diagnostics, reimport and playtest."""
    from backend.services import llm_client

    monkeypatch.setattr(get_settings(), "llm_vlm_base_url", "")
    state = await start_generation(prompt="Inspect the gate", script_pair=signal_scripts)
    client = await llm_client.get_llm_client()
    first, retry = [call["prompt"] for call in client.calls if call["role"] == "coder"]
    assert "GlobalSignalBus" not in first
    assert 'modules/gate.gd:4' in retry and 'Identifier "GlobalSignalBus"' in retry
    assert 'modules/gate.gd:5' in retry and 'Callable' in retry
    print(retry.split("VALIDATION FEEDBACK")[-1].split("Generate COMPLETE")[0])
    report = state["playtest_report"]
    assert state["success"] and state["attempt_number"] == 2, state["error_message"]
    assert report.success and report.frames_rendered == 900 and report.player_displacement > 0
    assert not report.import_errors and report.engine_errors == report.module_errors == 0
    assert (Path(state["godot_project_path"]) / "modules/gate.gd").read_text() == signal_scripts[1]
    print(Path(report.log_paths[0]).read_text())
    print(report.model_dump_json(include={"frames_rendered", "player_displacement", "engine_errors",
                                          "module_errors", "stability_score", "success"}))


@pytest.mark.skipif(not Path(get_settings().godot_worker_socket).is_socket(), reason="Requires isolated Godot")
@pytest.mark.parametrize("npc,quest", [("ferryman", None), ("postmaster", "mail"), ("baker", "supper"), ("gardener", "harvest")])
async def test_story_route(start_generation, monkeypatch, tmp_path, audio_http, npc, quest):
    from tests.generation.conftest import conversation
    from tests.generation.prompt_benchmark.runner import Case, Row, observe

    monkeypatch.setattr(get_settings(), "llm_vlm_base_url", "")
    prompt = f"Speak to the NPC (ID {npc})" + (f" to start a quest (ID {quest})" if quest else "")
    def story(gdd, plan):
        replies = conversation(npc, quest)(gdd, plan)
        if npc == "gardener":
            gdd["interaction_targets"] = [dict(id=npc, source="Speak", kind="dialogue", subject=npc, quest_id=quest)]
            # The only movement suggested by the provider belongs to the NPC.
            actors = replies[-2]["entities"]
            del actors[0]
            actors[0]["components"]["movement"] = {"behavior": "idle", "speed": 0}
        return replies

    state = await start_generation(prompt=prompt, script=story)
    assert state["success"], state.get("error_message")
    run_id = Path(state["workspace_path"]).name
    row = Row(id="story", profile="scripted", report="story", versions={}, project_id=run_id, run_id=run_id)
    expected = [f"dialogue:{npc}"] + ([f"quest:{quest}"] if quest else [])
    case = Case(id="story", goal="Talk", text=prompt, route=[npc], expected=expected, slots=["player"])
    await observe(case, row, tmp_path)
    print(row.model_dump_json())
    assert row.runtime_errors == 0 and row.observation.route_complete
    assert row.observation.events[:1 + len(expected)] == [f"interact:{npc}", *expected]


@pytest.mark.skipif(not Path(get_settings().godot_worker_socket).is_socket(), reason="Requires isolated Godot")
async def test_switch_route(start_generation, monkeypatch, tmp_path, audio_http):
    from tests.generation.conftest import switches
    from tests.generation.prompt_benchmark.runner import Row, load_cases, observe

    monkeypatch.setattr(get_settings(), "llm_vlm_base_url", "")
    case = load_cases()[8]
    state = await start_generation(prompt=case.text, script=switches)
    assert state["success"], state.get("error_message")
    run_id = Path(state["workspace_path"]).name
    row = Row(id=case.id, profile="scripted", report="switches", versions={}, project_id=run_id, run_id=run_id)
    await observe(case, row, tmp_path)
    print(row.model_dump_json())
    assert row.runtime_errors == 0 and row.observation.route_complete
    assert [s for s in row.observation.events if s.startswith("interact:")] == case.expected
