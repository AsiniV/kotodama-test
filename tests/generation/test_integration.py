"""Observe the files the graph actually sends to the playtester, before commit."""
import json
import shutil
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from backend.core import paths
from backend.schemas.agent_schemas import PlaytestConfig, PlaytestReport
from backend.services.godot_integrator import GodotIntegrator
from backend.services.ir_assembler import MAX_IR_RETRIES

pytestmark = pytest.mark.usefixtures("offline_audio")


def git(workspace, *args):
    return subprocess.check_output(["git", *args], cwd=workspace, text=True).strip()


@pytest.mark.parametrize("omissions", [1, MAX_IR_RETRIES, MAX_IR_RETRIES + 1])
async def test_l10n_repair(start_generation, memory_progress, omissions):
    play = AsyncMock(return_value=PlaytestReport(success=True, stability_score=95))
    state = await start_generation(play, omissions=omissions)
    workspace = Path(state["workspace_path"])
    progress = await memory_progress.get_progress(workspace.name)
    stages = [event.stage for event in progress.events]
    assert state["attempt_number"] == 1 and stages.count("qa") == 1
    assert state["ir_repair_attempts"] == min(omissions, MAX_IR_RETRIES)
    assert stages.count("localization") == 1 + state["ir_repair_attempts"]
    assert state.get("ir_repair_target") is None  # Checkpoints omit cleared fields.
    assert git(workspace, "status", "--porcelain") == ""
    if omissions > MAX_IR_RETRIES:
        assert not state["success"] and "l10n.missing_key" in state["error_message"]
        assert "read_gate" in state["error_message"] and "Rollback successful" in state["error_message"]
        assert not {"generate_audio", "integrate_godot", "playtest", "commit"}.intersection(stages)
        play.assert_not_awaited()
        assert git(workspace, "rev-parse", "HEAD") == git(workspace, "rev-parse", "baseline")
    else:
        assert state["success"] and state["game_ir_validation"]["ok"]
        assert stages.count("integrate_godot") == 1
        play.assert_awaited_once()
        committed = json.loads(git(workspace, "show", "HEAD:godot_project/data/localization.json"))
        assert committed == state["game_ir"]["localization_table"]
        assert committed["entries"]["en"] == {"read_gate": "Open the gate"}


@pytest.mark.parametrize("retry", [False, True])
async def test_start_builds_before_each_playtest(start_generation, memory_progress, monkeypatch, tmp_path, retry):
    # A template module with the same path must only be copied before coder runs.
    template = tmp_path / "template"
    shutil.copytree(paths.template_path(), template)
    (template / "modules").mkdir()
    (template / "modules/gate.gd").write_text("extends Node\n# template\n")
    monkeypatch.setattr(paths, "template_path", lambda: template)
    played = []

    async def play(config):
        assert isinstance(config, PlaytestConfig)
        workspace = Path(config.workspace_path)
        project = workspace / "godot_project"
        assert git(workspace, "rev-parse", "HEAD") == git(workspace, "rev-parse", "baseline")
        assert 'run/main_scene="res://scenes/levels/main_level.tscn"' in (project / "project.godot").read_text()
        scene = (project / "scenes/levels/main_level.tscn").read_text()
        layout = json.loads((project / "data/level_layout.json").read_bytes())
        assert len(layout["rooms"]) >= 2
        for room in layout["rooms"]:
            assert f'metadata/room_id = "{room["id"]}"' in scene
        sign, text = ("bridge", "Cross the bridge") if played else ("gate", "Open the gate")
        assert 'metadata/entity_id = "player"' in scene and f'metadata/entity_id = "{sign}"' in scene
        assert (project / f"modules/{sign}.gd").read_text() == f"extends Node\n# {sign} from coder\n"
        assert (project / f"scripts/entities/{sign}.gd").is_file()
        entries = json.loads((project / "data/localization.json").read_bytes())["entries"]
        assert entries["en"] == {f"read_{sign}": text}
        if retry and not played:
            assert "fr" in entries and (project / "assets/localization/fr.json").is_file()
        if played:
            assert "gate" not in scene and not (project / "scripts/entities/gate.gd").exists()
            assert (project / "modules/gate.gd").read_text() == "extends Node\n# template\n"
            assert "fr" not in entries and not (project / "assets/localization/fr.json").exists()
        # Publication renames the private Git tree. Compare its filesystem
        # identity so copying a different tree into place cannot pass.
        played.append((workspace.name, workspace.stat().st_dev, workspace.stat().st_ino))
        return PlaytestReport(success=True, stability_score=20 if retry and len(played) == 1 else 95)

    state = await start_generation(play, retry=retry)
    assert state["success"], state["error_message"]
    workspace = Path(state["workspace_path"])
    attempts = 2 if retry else 1
    assert state["attempt_number"] == attempts and played == [
        (workspace.name, workspace.stat().st_dev, workspace.stat().st_ino)
    ] * attempts
    assert state["qa_report"].passed and state["qa_report"].files_checked == 1
    assert state["game_ir_validation"]["ok"]
    progress = await memory_progress.get_progress(workspace.name)
    stages = ["qa", "localization", "generate_audio", "integrate_godot", "playtest"]
    assert [(e.stage, e.attempt_number) for e in progress.events if e.stage in stages] == [
        (stage, n) for n in range(1, attempts + 1) for stage in stages
    ]
    assert git(workspace, "log", "-1", "--format=%s").startswith("[result]")
    assert git(workspace, "status", "--porcelain") == ""
    committed = json.loads(git(workspace, "show", "HEAD:godot_project/data/localization.json"))
    assert committed == state["game_ir"]["localization_table"]


@pytest.mark.parametrize("failure", ["first", "entity_only", "retry", "wrong_path"])
async def test_failed_build_never_reaches_playtest_or_commit(start_generation, monkeypatch, memory_progress, failure):
    retry = failure == "retry"
    integrate = GodotIntegrator.integrate

    def broken_build(self):
        project = integrate(self)
        if failure == "wrong_path":
            return str(Path(project).parent)
        if retry and any(e.id == "gate" for e in self.ir.entities):
            return project
        raise OSError("build failed after writing scene")

    monkeypatch.setattr(GodotIntegrator, "integrate", broken_build)
    play = AsyncMock(return_value=PlaytestReport(success=False, stability_score=0))
    state = await start_generation(play, retry=retry, empty_files=failure == "entity_only")
    assert play.await_count == (1 if retry else 0)
    assert not state["success"] and state["attempt_number"] == (2 if retry else 1)
    assert state.get("playtest_report") is None and state.get("godot_project_path") is None
    detail = "Unexpected Godot project path" if failure == "wrong_path" else "build failed after writing scene"
    assert detail in state["error_message"] and "Rollback successful" in state["error_message"]
    workspace = Path(state["workspace_path"])
    progress = await memory_progress.get_progress(workspace.name)
    assert progress.status == "failed" and all(e.stage != "commit" for e in progress.events)
    assert git(workspace, "rev-parse", "HEAD") == git(workspace, "rev-parse", "baseline")
    assert git(workspace, "status", "--porcelain") == ""
    assert not (workspace / "godot_project/scenes/levels/main_level.tscn").exists()


async def test_retry_cannot_remove_translations_outside_project(start_generation, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    original = outside / "fr.json"
    original.write_bytes(b"untouched")

    async def play(config):
        sidecars = Path(config.workspace_path) / "godot_project/assets/localization"
        sidecars.rename(sidecars.with_name("previous"))
        sidecars.symlink_to(outside, target_is_directory=True)
        return PlaytestReport(success=False, stability_score=0)

    state = await start_generation(play, retry=True)
    assert not state["success"] and "Unsafe localization path" in state["error_message"]
    assert original.read_bytes() == b"untouched" and list(outside.iterdir()) == [original]


@pytest.mark.parametrize("repeat_error", [False, True])
async def test_coder_retry_uses_godot_import_errors(
    start_generation, worker_socket, web_cli, signal_scripts, repeat_error,
):
    """Godot can exit zero despite parse failures. Keep both playtests and the normal gate."""
    from backend.services import llm_client

    export = worker_socket.side_effect
    broken, fixed = signal_scripts
    scripts = [broken, broken if repeat_error else fixed]
    attempts = []

    async def simulate(command, project, env, log):
        if "--import" in command:
            if len(attempts) == 2:
                return await export(command, project, env, log)
            script = (project / "modules/gate.gd").read_text()
            attempts.append(script)
            if script == broken:
                log.write_text(
                    'SCRIPT ERROR: Parse Error: Identifier "GlobalSignalBus" not declared in the current scope.\n'
                    '          at: GDScript::reload (res://modules/gate.gd:4)\n'
                    'SCRIPT ERROR: Parse Error: Invalid argument for "connect()" function: argument 2 '
                    'should be "Callable" but is "AudioPlayer".\n'
                    '          at: GDScript::reload (res://modules/gate.gd:5)\n'
                    'SCRIPT ERROR: Parse Error: unrelated core script\n'
                    '          at: GDScript::reload (res://scripts/core/signal_bus.gd:1)\n'
                    + "unrelated output\n" * 200  # The first errors are outside log_output's 2 KB tail.
                )
            else:
                log.touch()
            return 0
        if "--script" not in command:
            return await export(command, project, env, log)
        scenario = json.loads(Path(command[-2]).read_bytes())
        observation = {
            "scene": "res://scenes/levels/main_level.tscn", "frames_rendered": scenario["max_frames"],
            "actions_executed": [step["action"] for step in scenario["steps"]],
            "player_displacement": 32, "fps_avg": 60, "fps_min": 60, "has_start_point": True,
            "has_end_point": True, "has_line_of_sight": True, "has_items": False,
            "has_dialogues": False, "has_quests": False,
        }
        noise = ("SCRIPT ERROR: Parse Error: unrelated bot log\n"
                 "          at: GDScript::reload (res://modules/gate.gd:2)\n")
        log.write_text((noise if len(attempts) == 1 else "") + "BotPlayer:report " + json.dumps(observation))
        return 0

    worker_socket.side_effect = simulate
    state = await start_generation(prompt="Inspect the gate", script_pair=scripts)
    client = await llm_client.get_llm_client()
    first, retry = [call for call in client.calls if call["role"] == "coder"]
    assert 'Identifier "GlobalSignalBus"' not in first["prompt"]
    assert 'modules/gate.gd:4' in retry["prompt"] and 'Identifier "GlobalSignalBus"' in retry["prompt"]
    assert 'modules/gate.gd:5' in retry["prompt"] and 'should be "Callable"' in retry["prompt"]
    assert 'SignalBus.connect("module_level_loaded", self, "_on_loaded")' in retry["prompt"]
    assert "unrelated" not in retry["prompt"]
    assert 'SignalBus.connect(' in first["system_prompt"] and 'Callable(self,' in first["system_prompt"]
    assert attempts == scripts and state["attempt_number"] == 2
    assert state["success"] is not repeat_error
    assert web_cli.await_count == (0 if repeat_error else 2)
    if repeat_error:
        assert "Rollback successful" in state["error_message"]
    else:
        assert not state["playtest_report"].import_errors


async def test_builtin_controls_need_no_generated_module(start_generation):
    """The core owns InputManager and the integrator binds movement and E."""
    from backend.services import llm_client

    play = AsyncMock(return_value=PlaytestReport(success=True, stability_score=95))
    description = "У канала нажми E у шлюза (ID gate)."
    state = await start_generation(play, prompt=description, component_only=True)
    client = await llm_client.get_llm_client()
    requests = {call["role"]: call for call in client.calls}
    assert '"estimated_modules": []' in requests["designer"]["prompt"]
    assert '"required_modules":[]' in requests["architect"]["prompt"]
    assert description in requests["coder"]["prompt"]
    assert set(requests["coder"]["response_model"].model_fields) == {"entities"}
    assert state["success"] and state["attempt_number"] == 1
    assert state["generated_files"] == [] and state["qa_report"].passed
    play.assert_awaited_once()
    project = Path(state["godot_project_path"])
    assert not list((project / "modules").rglob("*.gd"))
    assert 'InputManager="*res://scripts/core/input_manager.gd"' in (project / "project.godot").read_text()
    assert 'extends "res://scripts/modules/movement.gd"' in (project / "scripts/entities/player.gd").read_text()
    scene = (project / "scenes/levels/main_level.tscn").read_text()
    assert 'res://scripts/modules/interactable.gd' in scene
    assert 'name="Interaction" type="Area2D" parent="World/gate"' in scene
    assert 'name="Interaction" type="Area2D" parent="World/Player"' not in scene


@pytest.mark.parametrize("npc,quest,failures,ghost", [
    ("ferryman", None, 0, None), ("postmaster", "mail", 1, "both"),
    ("baker", "supper", 1, "item"), ("baker", "supper", 3, "npc"), ("baker", "supper", 3, "item"),
])
async def test_conversation_references(start_generation, npc, quest, failures, ghost):
    from backend.services import llm_client
    from tests.generation.conftest import conversation

    prompt = f"Speak to the NPC (ID {npc})" + (f" to start a quest (ID {quest})" if quest else "")
    play = AsyncMock(return_value=PlaytestReport(success=True, stability_score=95))
    state = await start_generation(play, prompt=prompt, script=conversation(npc, quest, failures=failures, ghost=ghost))
    assert state["ir_repair_attempts"] == min(failures, MAX_IR_RETRIES), state.get("error_message")
    if failures > MAX_IR_RETRIES:
        assert not state["success"] and "Rollback successful" in state["error_message"]
        assert ("village_elder" if ghost == "npc" else quest) in state["error_message"]
        play.assert_not_awaited()
    else:
        assert state["success"], state.get("error_message")
        ir = state["game_ir"]
        assert ir["localization_table"]["entries"]["en"]["dl_shipwright_dock_start"] == "Can I help?"
        actor = next(e for e in ir["entities"] if e["id"] == npc)
        assert actor["components"]["interactable"]["dialogue_id"] == "greeting"
        if quest:
            assert actor["components"]["quest_giver"]["quest_ids"] == [quest]
    calls = (await llm_client.get_llm_client()).calls
    for call in calls:
        if call["role"] in ("dialogue_writer", "quest_designer"):
            assert prompt in call["prompt"]
    if failures:
        attempts = [c["prompt"] for c in calls if c["role"] == "quest_designer"]
        assert len(attempts) == 1 + min(failures, MAX_IR_RETRIES)
        assert "VALIDATION FEEDBACK" in attempts[1] and "unknown" in attempts[1]
