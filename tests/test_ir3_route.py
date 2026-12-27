"""H10 offline. Exercise the real v3 builder, Unix protocol and worker with a scripted CLI."""

import json
import shutil
from pathlib import Path

import pytest
from PIL import Image

from backend.core import paths
from backend.services.godot_v3.route import DRIVER, REPORT, RoutePlan, Trace, read_trace
from tests.live import ir3_route as live

EVIDENCE = Path(__file__).parent / "live/artifacts/h10"


@pytest.fixture(autouse=True)
def core(monkeypatch):
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")


@pytest.mark.parametrize("case", live.CASES)
async def test_worker_route(tmp_path, worker_socket, case):
    async def simulate(command, project, env, log):
        assert (project / "scripts/bot_player/bot_player.gd").read_bytes() == DRIVER.read_bytes()
        modes = json.loads((project / "data/modes_3d.json").read_bytes())
        world = json.loads((project / "data/world_3d.json").read_bytes())
        assert (modes["modes"]["walk"]["controls"] == "pointer") == (case == "no_controls")
        assert (modes["routes"]["cafe"]["walk"]["door"]["condition"] == {"flag": "never_set"}) == (
            case == "disabled_door"
        )
        assert world["entities"]["counter"]["interactable"]["one_shot"] == (case != "repeat_reward")
        if "--import" in command:
            assert "--headless" in command
        else:
            assert command[:2] == ["xvfb-run", "-a"] and "--headless" not in command
            assert command[command.index("--display-driver") + 1] == "x11"
            assert command[command.index("--script") + 1] == "res://scripts/bot_player/bot_player.gd"
            scenario = json.loads(Path(command[-2]).read_bytes())
            assert scenario == {"route": live.PLAN.model_dump()["route"], "max_frames": 190}
            for png in (EVIDENCE / case).glob("*.png"):
                shutil.copyfile(png, Path(command[-1]) / png.name)
        shutil.copyfile(EVIDENCE / case / log.name, log)
        return 0

    worker_socket.side_effect = simulate
    trace = await live.run_route(tmp_path, case)
    assert worker_socket.await_count == 2
    assert live.assess(trace) == live.CASES[case]
    live.check_frames(tmp_path / "output")
    (candidate,) = tmp_path.glob("candidate-*/godot_project")
    assert not (candidate / "scripts/bot_player").exists()


@pytest.mark.parametrize(
    ("stage", "message", "code"),
    [
        ("import.log", "SCRIPT ERROR: Parse Error", 0),
        ("bot.log", "ERROR: shutdown", 0),
        ("bot.log", "module_walk ERROR on exit", 0),
        ("bot.log", "CRITICAL: cleanup", 0),
        ("bot.log", "Unhandled Exception", 0),
        ("bot.log", "", 137),
    ],
)
async def test_full_process_required_even_with_a_passing_report(tmp_path, worker_socket, stage, message, code):
    async def simulate(command, project, env, log):
        log.write_text((EVIDENCE / "loop" / log.name).read_text() + (message if stage == log.name else ""))
        return code if stage == log.name else 0

    worker_socket.side_effect = simulate
    with pytest.raises(RuntimeError if code else ValueError, match="code 137" if code else stage):
        await live.run_route(tmp_path, "loop")


@pytest.mark.parametrize(
    "plan",
    [
        {"route": []},
        {"route": [{"action": "res://bad.gd", "ticks": 1}]},
        {"route": [{"action": "interact", "ticks": True}]},
        {"route": [{"action": "interact", "ticks": 0}]},
        {"route": [{"action": "move_left", "ticks": 1, "expected": "win"}]},
        {**live.PLAN.model_dump(), "time_scale": 4},
        {**live.PLAN.model_dump(), "expected": ["cafe", "cellar"]},
    ],
)
def test_only_bounded_player_input(plan):
    with pytest.raises(ValueError):
        RoutePlan.model_validate(plan)


def test_missing_or_blank_final_frame_fails(tmp_path):
    shutil.copyfile(EVIDENCE / "loop/frame-1.png", tmp_path / "frame-1.png")
    with pytest.raises(FileNotFoundError):
        live.check_frames(tmp_path)
    Image.new("RGB", (960, 540)).save(tmp_path / f"frame-{live.PLAN.max_frames}.png")
    with pytest.raises(AssertionError, match="Blank"):
        live.check_frames(tmp_path)


def test_one_complete_report_required(tmp_path):
    shutil.copyfile(EVIDENCE / "loop/import.log", tmp_path / "import.log")
    log = tmp_path / "bot.log"
    original = (EVIDENCE / "loop/bot.log").read_text()
    trace = read_trace(EVIDENCE / "loop", live.PLAN)
    for bad in ("", original * 2, REPORT + "{", original.replace('"ticks":16', '"ticks":12')):
        log.write_text(bad)
        with pytest.raises(ValueError):
            read_trace(tmp_path, live.PLAN)
    trace.samples.pop()
    log.write_text(REPORT + trace.model_dump_json())
    with pytest.raises(ValueError, match="Incomplete"):
        read_trace(tmp_path, live.PLAN)


@pytest.mark.parametrize(
    ("index", "changes", "reason"),
    [
        (None, {"time_scales": [1, 4, 1]}, "environment"),
        (None, {"display": "headless"}, "environment"),
        (None, {"trailing_events": [["load", "cellar"]]}, "unexpected_event"),
        (0, {"inventory": {"cafe_pass": 1}}, "premature_token"),
        (1, {"position": [0, 0, 0]}, "movement"),
        (1, {"contacts": []}, "contact"),
        (1, {"areas": []}, "contact"),
        (2, {"events": []}, "token"),
        (2, {"inventory": {}}, "token"),
        (3, {"areas": []}, "door_contact"),
        (4, {"events": []}, "zone_change"),
        (4, {"zone": "cafe", "state_zone": "cafe"}, "zone_change"),
        (4, {"state_zone": "cafe"}, "identity"),
        (4, {"actor": "player"}, "identity"),
        (5, {"position": [-1, 0, 1]}, "cellar_movement"),
        (5, {"areas": ["stairs"]}, "cellar_movement"),
        (5, {"position": [-1, -2, 1]}, "cellar_movement"),
        (5, {"operations": []}, "lost_token"),
        (6, {"areas": []}, "stairs_contact"),
        (7, {"position": [-1, 0, 1]}, "return"),
        (7, {"events": [["load", "cafe"]]}, "return"),
        (8, {"contacts": []}, "retry"),
        (9, {"events": []}, "retry"),
        (9, {"inventory": {}}, "lost_token"),
        (9, {"inventory": {"cafe_pass": 2}}, "duplicate_token"),
        (9, {"events": [["target", "counter", "player_0"], ["grant"]]}, "duplicate_token"),
    ],
)
def test_independent_verdict(index, changes, reason):
    data = read_trace(EVIDENCE / "loop", live.PLAN).model_dump(mode="json")
    (data if index is None else data["samples"][index]).update(changes)
    assert live.assess(Trace.model_validate_json(json.dumps(data))) == reason
