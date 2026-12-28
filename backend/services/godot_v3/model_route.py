"""Verify actual imported resources, grant owners and pickup visuals before publication."""

import math

from backend.schemas.agent_schemas import GamePlan3D
from backend.services.godot_v3.route import RoutePlan, Step, Trace


def inputs() -> RoutePlan:
    return RoutePlan(route=[
        Step(action="move_left", ticks=28),
        Step(action="interact", ticks=10),
        Step(action="interact", ticks=10),
        Step(action="move_right", ticks=56),
        Step(action="interact", ticks=10),
        Step(action="interact", ticks=10),
    ])


def verify(plan: GamePlan3D, ids: dict[str, str], trace: Trace) -> None:
    tokens = {a.entity_id: a.token_id for a in plan.actions}
    inventory, operations, flags = {}, [], {}
    for i, sample in enumerate(trace.samples):
        if sample.actor != "player" or sample.zone != plan.start_zone_id or sample.state_zone != sample.zone:
            raise ValueError(f"Wrong model room or player at step {i}")
        events = [["load", plan.start_zone_id]] if i == 0 else []
        if i in (2, 5):
            owner = ids["tool" if i == 2 else "reward"]
            token = tokens[owner]
            if owner not in trace.samples[i - 1].areas:
                raise ValueError(f"Did not reach pickup {owner}")
            op = f"grant_token:{owner}:{token}:1"
            inventory[token] = 1
            operations.append(op)
            flags[owner] = True
            events = [["grant", owner, "player", "grant_token", token, op], ["target", owner, "player"]]
        if (sample.events != events or sample.flags != flags or sample.inventory != inventory
                or sample.operations != operations or sample.hud != f"Tokens: {len(inventory)}"):
            raise ValueError(f"Wrong model pickup or retry at step {i}")
        for recipe in plan.asset_recipes:
            owner = recipe.owner_id
            view = sample.models.get(owner)
            if (not view or view.glb != f"res://models/{recipe.asset_id}/model.glb"
                    or view.carried != (owner == ids["tool"] and owner in flags)
                    or view.visible != (owner != ids["reward"] or owner not in flags)
                    or view.solid != (owner not in flags)):
                raise ValueError(f"Wrong GLB or pickup visual for entity {owner} at step {i}")
    if math.dist(trace.samples[1].position, trace.samples[4].position) < 2:
        raise ValueError("Incomplete walk between pickups")
