"""Opt-in H10. One input tape and one independent oracle for all four scenes."""

import json
import math
import os
import shutil
from pathlib import Path

import pytest
from PIL import Image

from backend.core import paths
from backend.core.config import get_settings
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3.route import RoutePlan, Step, Trace, play_route

FIXTURE = paths.REPO_ROOT / "tests/fixtures/door_ir_v3.json"
CASES = {"loop": None, "no_controls": "movement", "disabled_door": "zone_change", "repeat_reward": "duplicate_token"}
PLAN = RoutePlan(
    route=[
        Step(action="move_left", ticks=16),
        Step(action="interact", ticks=10),
        Step(action="move_right", ticks=37),
        Step(action="interact", ticks=18),
        # Walk off the stairs before trying to return.
        Step(action="move_right", ticks=32),
        Step(action="move_left", ticks=32),
        Step(action="interact", ticks=18),
        Step(action="move_left", ticks=16),
        Step(action="interact", ticks=10),
    ]
)


async def run_route(tmp_path: Path, case: str) -> Trace:
    payload = json.loads(FIXTURE.read_bytes())
    graph = payload["mode_graph"]
    door = next(edge for edge in graph["transitions"] if edge["trigger_id"] == "door")
    if case == "no_controls":
        start = next(m for m in graph["modes"] if m["mode_id"] == graph["start_mode_id"])
        start["controls"] = "pointer"
    elif case == "disabled_door":
        door["condition"] = {"flag": "never_set"}
    elif case == "repeat_reward":
        counter = next(e for e in payload["entities"] if e["entity_id"] == "counter")
        counter["components"]["interactable"]["one_shot"] = False
        # Repeatable rewards do not set the one-shot flag. Keep the door usable to isolate the defect.
        door["condition"] = True
    project = Path(integrate_godot_project("door", payload, workspace_path=tmp_path))
    return await play_route(project, tmp_path / "output", PLAN)


def assess(trace: Trace) -> str | None:
    """Compare actual body positions, physics contacts, SignalBus and WorldState at the same steps."""
    if trace.scene != "res://scenes/room_3d.tscn" or trace.display != "X11" or trace.time_scales != [1]:
        return "environment"
    actor = "player_0"
    operation = "grant_token:counter:cafe_pass:1"
    target = ["target", "counter", actor]
    grant = ["grant", "counter", actor, "grant_token", "cafe_pass", operation]
    start, counter, paid, door, cellar, away, stairs, back, again, end = trace.samples
    if any(s.actor != actor or s.zone != s.state_zone for s in trace.samples):
        return "identity"
    if start.events != [["load", "cafe"]] or start.zone != "cafe" or math.dist(start.position, (0, 0, 0)) > 0.01:
        return "start"
    # The counter's right face is x = -0.775 m. The capsule radius is 0.35 m.
    touch = (-0.425, 0, 0)
    if math.dist(counter.position, touch) > 0.05 or math.dist(door.position, (1.45, 0, 0)) > 0.10:
        return "movement"
    if "counter" not in counter.contacts or "counter" not in counter.areas or math.dist(paid.position, touch) > 0.05:
        return "contact"
    if start.inventory or start.operations or counter.inventory or counter.operations or counter.events:
        return "premature_token"
    if paid.events != [grant, target] or paid.inventory != {"cafe_pass": 1} or paid.operations != [operation]:
        return "token"
    if any(s.zone != "cafe" for s in (counter, paid, door)) or "door" not in door.areas or door.events:
        return "door_contact"
    if (
        cellar.zone != "cellar"
        or math.dist(cellar.position, (-1, 0, 1)) > 0.01
        or cellar.events != [["load", "cellar"], ["zone", "cafe", "cellar", "ok"]]
    ):
        return "zone_change"
    # A spawn offset or a fall must never count as walking. Compare local XZ within one zone.
    walked = math.dist(away.position[::2], cellar.position[::2])
    if away.zone != "cellar" or away.events or "stairs" in away.areas or not 1.5 <= walked <= 1.7:
        return "cellar_movement"
    if (
        stairs.zone != "cellar"
        or stairs.events
        or "stairs" not in stairs.areas
        or math.dist(stairs.position, cellar.position) > 0.01
    ):
        return "stairs_contact"
    if (
        back.zone != "cafe"
        or math.dist(back.position, (0, 0, 0)) > 0.01
        or back.events != [["load", "cafe"], ["zone", "cellar", "cafe", "ok"]]
    ):
        return "return"
    if (
        again.zone != "cafe"
        or end.zone != "cafe"
        or again.events
        or "counter" not in again.contacts
        or "counter" not in again.areas
        or target not in end.events
        or any(math.dist(s.position, touch) > 0.05 for s in (again, end))
    ):
        return "retry"
    if any(e and e[0] == "grant" for e in end.events) or any(
        s.inventory.get("cafe_pass", 0) > 1 or len(s.operations) > 1 for s in trace.samples
    ):
        return "duplicate_token"
    if end.events != [target] or trace.trailing_events:
        return "unexpected_event"
    if any(s.inventory != {"cafe_pass": 1} or s.operations != [operation] for s in trace.samples[2:]):
        return "lost_token"
    return None


def check_frames(output: Path) -> None:
    for frame in (1, PLAN.max_frames):
        with Image.open(output / f"frame-{frame}.png", formats=["PNG"]) as image:
            assert image.size == (960, 540)
            assert image.convert("RGB").getcolors(16) is None, "Blank 3D viewport"


@pytest.mark.parametrize("case", CASES)
async def test_ir3_route(tmp_path, case):
    if not Path(get_settings().godot_worker_socket).is_socket():
        pytest.skip("Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3+ worker with Xvfb/X11")
    trace = await run_route(tmp_path, case)
    output = tmp_path / "output"
    artifacts = Path(os.getenv("IR3_ROUTE_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-route"))
    shutil.copytree(output, artifacts / case, dirs_exist_ok=True)
    check_frames(output)
    reason = assess(trace)
    print(case, reason or "passed", trace.samples[-1].inventory, artifacts / case)
    assert reason == CASES[case], trace
