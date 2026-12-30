"""Acceptance for published v3 profiles. Only key presses cross into the H10 driver."""

import math
from pathlib import Path
from typing import Literal

from PIL import Image
from pydantic import BaseModel

from backend.schemas.agent_schemas import GamePlan3D
from backend.services import local_profiles, model_set
from backend.services.cafe_plan import cafe_terms
from backend.services.godot_v3 import (
    MAIN_SCENE,
    build_route,
    cafe_loop,
    floor_route,
    hybrid_loop,
    local_route,
    model_route,
)
from backend.services.godot_v3.route import RoutePlan, Step, Trace, play_route
from backend.services.hybrid_plan import hybrid_terms


class RoundTripReport(BaseModel):
    """Only recorded after the H10 route and both frames have passed."""

    rooms_visited: list[str]
    log_paths: list[str]
    screenshots: list[str]


def inputs(plan: GamePlan3D) -> RoutePlan:
    toward, across = ("move_left", "move_right") if plan.counter_side == "left" else ("move_right", "move_left")
    return RoutePlan(
        route=[
            Step(action=toward, ticks=46),
            Step(action="interact", ticks=10),
            Step(action=across, ticks=92),
            Step(action="interact", ticks=24),
            Step(action=toward, ticks=48),
            Step(action="interact", ticks=24),
            Step(action=toward, ticks=46),
            Step(action="interact", ticks=10),
        ]
    )


def verify(plan: GamePlan3D, trace: Trace) -> None:
    if (
        trace.scene != f"res://{MAIN_SCENE}"
        or trace.display != "X11"
        or trace.time_scales != [1]
        or trace.trailing_events
    ):
        raise ValueError("Invalid 3D route environment or late events")
    if ids := model_set.bindings(plan):
        model_route.verify(plan, ids, trace)
        return
    if workshop := hybrid_terms(plan):
        hybrid_loop.verify(workshop, trace)
        return
    if terms := cafe_terms(plan):
        cafe_loop.verify(terms, trace)
        if plan.player_clips and (
            "walk" not in trace.samples[1].advanced or "attack" not in trace.samples[11].advanced
        ):
            raise ValueError("Missing visible walk or attack playback")
        return
    if local := local_profiles.identify(plan):
        local_route.verify(local, trace)
        return
    if tour := build_route.tour(plan):
        tour.verify(trace)
        return
    home = plan.start_zone_id
    away = next(zone for zone in plan.zones if zone != home)
    doors = {edge.target_zone_id: edge.trigger_id for edge in plan.transitions}
    (grant,) = plan.actions
    owner, token = grant.entity_id, grant.token_id
    operation = f"grant_token:{owner}:{token}:1"
    target = ["target", owner, "player"]
    first, touch, paid, outward, arrival, inward, returned, retry, end = trace.samples
    for i, sample in enumerate(trace.samples):
        zone = away if i in (4, 5) else home
        if sample.actor != "player" or sample.zone != zone or sample.state_zone != zone:
            raise ValueError(f"3D transition or identity failed at step {i}, expected {zone}")
        if sample.camera != ("follow" if zone == away else "isometric"):
            raise ValueError(f"Wrong 3D camera at step {i}")
        if (
            sample.inventory != ({token: 1} if i >= 2 else {})
            or sample.operations != ([operation] if i >= 2 else [])
            or sample.hud != ("Tokens: 1" if i >= 2 else "Tokens: 0")
        ):
            raise ValueError(f"3D token or HUD mismatch at step {i}")
    expected = [
        [["load", home]],
        [],
        [["grant", owner, "player", "grant_token", token, operation], target],
        [],
        [["load", away], ["zone", home, away, "ok"]],
        [],
        [["load", home], ["zone", away, home, "ok"]],
        [],
        [target],
    ]
    if [s.events for s in trace.samples] != expected:
        raise ValueError("Unexpected 3D grant, transition or retry events")
    if any(math.dist(s.position, (0, 0, 0)) > 0.02 for s in (first, arrival, returned)):
        raise ValueError("Wrong 3D arrival point")
    if any(owner not in s.contacts or owner not in s.areas for s in (touch, retry)):
        raise ValueError("Missing physical contact at 3D token owner")
    if any(math.dist(touch.position, s.position) > 0.05 for s in (paid, retry, end)):
        raise ValueError("3D counter positions diverged")
    if (
        doors[away] not in outward.areas
        or doors[home] not in inward.areas
        or math.dist(first.position, touch.position) < 1.65
        or math.dist(paid.position, outward.position) < 4.4
        or math.dist(arrival.position, inward.position) < 2.2
    ):
        raise ValueError("Incomplete 3D walk to counter or doors")


class BlockedEntryError(ValueError):
    """A complete H10 trace reported a rejected destination in the isolated physics space."""

    def __init__(self, source: str, target: str, reason: str, frame: Path):
        super().__init__(f"3D transition {source} to {target} rejected: {reason}")
        self.source, self.target, self.reason, self.frame = source, target, reason, frame


async def play_round_trip(
    project: Path, plan: GamePlan3D, *, extension: Literal["floor", "workshop", "recipe"] | None = None,
    save_copy: str | None = None, attempt: int = 1,
) -> RoundTripReport:
    if extension:
        route = floor_route.inputs(plan)
    elif model_set.bindings(plan):
        route = model_route.inputs()
    elif hybrid_terms(plan):
        route = hybrid_loop.inputs()
    elif cafe_terms(plan):
        route = cafe_loop.inputs()
    elif local := local_profiles.identify(plan):
        route = local_route.inputs(local)
    elif tour := build_route.tour(plan):
        route = tour.inputs()
    else:
        route = inputs(plan)
    output = project.parent / "playtests" / f"run-{extension or 1}"
    if attempt > 1:
        output = output.with_name(f"{output.name}-attempt-{attempt}")
    output.parent.mkdir(exist_ok=True)
    if extension:
        trace = await play_route(project, output, route, save_copy=save_copy)
    else:
        trace = await play_route(project, output, route)
    screenshots = [output / f"frame-{frame}.png" for frame in (1, route.max_frames)]
    for path in screenshots:
        with Image.open(path, formats=["PNG"]) as image:
            if image.size != (960, 540) or image.convert("RGB").getcolors(16) is not None:
                raise ValueError("Missing or blank 3D viewport")
    if (trace.scene == f"res://{MAIN_SCENE}" and trace.display == "X11"
            and trace.time_scales == [1] and not trace.trailing_events):
        for sample in trace.samples:
            for event in sample.events:
                match event:
                    case ["zone", source, target, ("floor" | "spawn") as reason] if source == sample.zone:
                        raise BlockedEntryError(source, target, reason, screenshots[-1])
    (floor_route.verify if extension else verify)(plan, trace)
    # Pass/fail only. No 2D scoring, VLM or code repair for this trusted scene.
    return RoundTripReport(
        rooms_visited=[s.zone for s in trace.samples if ["load", s.zone] in s.events],
        log_paths=[str(output / name) for name in ("import.log", "bot.log")],
        screenshots=[str(path) for path in screenshots],
    )
