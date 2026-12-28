"""H10 worker acceptance for an added floor. Never send game data or expectations to the driver."""

from math import dist

from backend.schemas.agent_schemas import GamePlan3D
from backend.services.godot_v3 import MAIN_SCENE
from backend.services.godot_v3.module_edit import HALL
from backend.services.godot_v3.route import RoutePlan, Step, Trace


def inputs(plan: GamePlan3D) -> RoutePlan:
    path = []
    if plan.build:
        path.append(Step(action="move_left", ticks=36))
    elif plan.ledger:
        path.append(Step(action="move_right", ticks=30))
    return RoutePlan(
        route=[
            *path,
            Step(action="move_down", ticks=56 if plan.build else 44),
            Step(action="interact", ticks=30),
            Step(action="move_down", ticks=44),
            Step(action="interact", ticks=30),
        ]
    )


def verify(plan: GamePlan3D, trace: Trace) -> None:
    home = plan.start_zone_id
    if (
        trace.scene != f"res://{MAIN_SCENE}"
        or trace.display != "X11"
        or trace.time_scales != [1]
        or trace.trailing_events
        or len(trace.samples) != len(inputs(plan).route) + 1
    ):
        raise ValueError("Invalid floor route")
    start = trace.samples[0]
    outward, arrival, inward, returned = trace.samples[-4:]
    if start.events != [["load", home]] or start.operations:
        raise ValueError("Unexpected initial floor state")
    for i, sample in enumerate(trace.samples):
        zone = HALL if sample is arrival or sample is inward else home
        if (
            sample.actor != "player"
            or sample.zone != zone
            or sample.state_zone != zone
            or sample.inventory != start.inventory
            or sample.operations != start.operations
            or (sample.economy and (not start.economy or sample.economy.health != start.economy.health))
            or (start.economy and not sample.economy)
        ):
            raise ValueError(f"Floor identity, zone or balance changed at step {i}")
    for touch, end, door in [(outward, arrival, "m5_floor_up"), (inward, returned, "m5_floor_down")]:
        if (
            door not in touch.areas
            or end.events != [["load", end.zone], ["zone", touch.zone, end.zone, "ok"]]
            or dist(touch.position, start.position if touch is outward else arrival.position) < 1.5
        ):
            raise ValueError(f"Failed staircase at {door}")
    if dist(returned.position, start.position) > 0.02 or dist(arrival.position, (0, 0, 0)) > 0.02:
        raise ValueError("Wrong staircase arrival")
