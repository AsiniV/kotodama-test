"""Opt-in H38 probe. Use a private snapshot and the isolated worker only."""

import json
import os
import shutil
from pathlib import Path

import pytest

from backend.agents.playtester import BOT_SCRIPT
from backend.core import paths
from backend.core.config import get_settings
from backend.services.godot_dispatch import copy_project, dispatch
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3.module_api import API, ModuleCommand
from backend.services.godot_v3.route import ERROR

ACTOR = "player_0"  # The H07 fixture already has an entity named player.


def arena():
    ir = json.loads((paths.REPO_ROOT / "tests/fixtures/kiosk_ir_v3.json").read_bytes())
    ir["spawn_transform"]["position"]["z"] = 1.2
    ir["entities"][0]["transform"]["position"]["x"] = 4
    ir["entities"].append({
        "entity_id": "rival", "zone_id": "pier", "transform": {"position": {"x": 1.5, "y": 0, "z": 1.2}},
        "components": {"body": "actor", "combat": {"team": "red", "max_health": 6}},
    })
    ir["player_combat"] = {
        "team": "blue", "max_health": 10, "melee": {"damage": 3, "radius": 2.25, "cooldown_ms": 600},
    }
    ir["mode_graph"] = {
        "start_mode_id": "combat", "terminal_states": [{"zone_id": "pier", "mode_id": "combat"}],
        "modes": [{"mode_id": "combat", "controls": "character", "camera": "follow", "ui": "hud",
                   "allowed_actions": ["move", "interact", "attack"]}],
    }
    return ir


def scenario():
    def command(action, **params):
        fields = {"actor_id": ACTOR, **params}
        return ModuleCommand(api_version=API.api_version, action=action, params=fields).model_dump()

    use = command("interact", owner_id="desk-7")
    hit = command("attack")
    return {
        "max_frames": 120,
        "events": list(API.events),
        "requests": [
            {**use, "api_version": "0.9"},
            {**use, "action": "apply_grant"},
            {**use, "signal": "module_token_granted"},
            {**hit, "params": {"actor_id": ACTOR, "damage": 999}},
            command("attack", actor_id="rival"),
            command("interact", owner_id="player"),  # real ID, out of reach
            use, use, hit, hit,
        ],
    }


async def run_probe(tmp_path):
    project = Path(integrate_godot_project("api", arena(), workspace_path=tmp_path))
    snapshot, output = tmp_path / "input", tmp_path / "output"
    copy_project(project, snapshot)
    driver = snapshot / BOT_SCRIPT
    driver.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), driver)
    result = await dispatch(snapshot, output, timeout=60, kind="playtest", scenario=scenario())
    logs = [(output / name).read_text() for name in ("import.log", "bot.log")]
    # The report deliberately includes "module_*" names and rejected commands' "error" fields.
    diagnostics = [line for log in logs for line in log.splitlines() if not line.startswith("H38 ")]
    assert result["status"] == "ok" and all(logs) and not any(map(ERROR.search, diagnostics)), (result, diagnostics)
    (report,) = (json.loads(line[4:]) for line in logs[1].splitlines() if line.startswith("H38 "))
    return report


def check_probe(report):
    assert report["channels"] == {
        name: [f"{k}: {'int' if v == 'int' else 'String'}" for k, v in fields.items()]
        for name, fields in API.events.items()
    }
    errors = [
        "api_version", "action", "commands.interact.signal", "commands.attack.params.damage",
        "commands.attack.params.actor_id", "commands.interact.requires",
        None, "commands.interact.requires", None, "commands.attack.requires",
    ]
    assert report["results"] == [
        [{"accepted": False, "error": error}, False] if error else [{"accepted": True}, True] for error in errors
    ]
    grant = "grant_token:desk-7:ferry-ticket:1"
    assert report["events"] == [["desk-7", ACTOR, "grant_token", "ferry-ticket", grant], ["rival", ACTOR, 3, 3]]
    assert report["operations"] == [grant] and report["inventory"] == {"ferry-ticket": 1} and report["health"] == 3


async def test_module_api(tmp_path):
    if not Path(get_settings().godot_worker_socket).is_socket():
        pytest.skip("Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3+ worker with Xvfb")
    report = await run_probe(tmp_path)
    check_probe(report)
    artifacts = Path(os.getenv("IR3_MODULE_API_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-module-api"))
    shutil.copytree(tmp_path / "output", artifacts, dirs_exist_ok=True)
    print("H38", json.dumps(report, sort_keys=True))
