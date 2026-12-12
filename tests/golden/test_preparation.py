"""Check the exact project and scenario that the live regression will consume."""

import json
import sys
from pathlib import Path

import pytest
from PIL import Image

from backend.agents import playtester
from backend.schemas.agent_schemas import PlaytestConfig


def test_integrated_golden_project(golden_game):
    ir, project, config = golden_game
    assert 'run/main_scene="res://scenes/levels/main_level.tscn"' in (project / "project.godot").read_text()
    scene = (project / "scenes/levels/main_level.tscn").read_text()
    assert json.loads((project / "data/level_layout.json").read_bytes()) == ir.level_layout.model_dump(mode="json")
    assert json.loads((project / "data/entities.json").read_bytes())["entities"] == [
        e.model_dump(mode="json") for e in ir.entities
    ]
    for asset in ir.asset_manifest:
        if asset.kind == "sprite":
            assert f'path="{asset.path}"' in scene
            with Image.open(project / asset.path.removeprefix("res://")) as image:
                owner = next(e for e in ir.entities if e.id == asset.entity_id)
                expected_size = (64, 64) if owner.type == "player" else (16, 16)
                assert image.format == "PNG" and image.size == expected_size
                image.verify()
    for room_id in config.room_route:
        assert f'metadata/room_id = "{room_id}"' in scene
    assert playtester.build_scenario(config) == {
        "max_frames": config.max_frames, "steps": [{"frame": 1, "action": "move"}],
        "room_route": config.room_route,
    }


@pytest.mark.parametrize(("visited", "reached", "passes"), [
    (["room_0"], False, False),
    (["room_0", "room_2"], True, False),
    (["room_0", "room_1", "room_2"], False, False),
    (["room_0", "room_1", "room_2"], True, True),
])
async def test_report_requires_observed_route(tmp_path, monkeypatch, visited, reached, passes):
    project = tmp_path / "godot_project"
    project.mkdir()
    (project / "project.godot").write_text("config_version=5\n")
    config = PlaytestConfig(workspace_path=str(tmp_path), scenario=["move"],
                            room_route=["room_0", "room_1", "room_2"])
    observation = dict(scene="res://scenes/levels/main_level.tscn", actions_executed=["move"],
                       frames_rendered=config.max_frames, player_displacement=32, fps_avg=60, fps_min=60,
                       has_start_point=True, has_end_point=True, has_line_of_sight=True,
                       has_items=False, has_dialogues=False, has_quests=False,
                       rooms_visited=visited, reached_end_point=reached)

    async def mock_process(command, project, env, log):
        if "--import" in command:
            log.touch()
        else:
            scenario = Path(command[command.index("--") + 1])
            assert json.loads(scenario.read_bytes())["room_route"] == config.room_route
            log.write_text("BotPlayer:report " + json.dumps(observation))
        return 0

    monkeypatch.setattr(playtester, "_run_process", mock_process)
    report = await playtester.AIPlaytesterAgent(sys.executable).execute(config)
    assert report.success is passes
    assert report.rooms_visited == visited and report.reached_end_point is reached
