"""Worker acceptance for a funded workshop with unobstructed return trips."""

from dataclasses import dataclass
from math import dist

from backend.schemas.agent_schemas import GamePlan3D
from backend.services.godot_v3.route import PointerStep, RoutePlan, Step, Trace


@dataclass(frozen=True)
class Tour:
    home: str
    # Outbound trigger, destination, return trigger in the builder's slot order.
    legs: list[tuple[str, str, str]]
    currency: str
    balance: int
    price: int
    right_exit: bool = False

    def inputs(self) -> RoutePlan:
        route = [
            Step(action="interact", ticks=10),
            PointerStep(action="left", ticks=24, point=(-2.1, 2.4)),
            Step(action="interact", ticks=10),
        ]
        # The first two empty-room slots are at x = -3 and +3. At 22 degrees
        # yaw and 3 m/s, each trip needs about 22 vertical and 56 horizontal ticks.
        for index in range(len(self.legs)):
            for right in (self.right_exit or index == 1, False):
                route.extend(
                    [
                        Step(action="move_down" if right else "move_up", ticks=22),
                        Step(action="move_right" if right else "move_left", ticks=56),
                        Step(action="interact", ticks=24),
                    ]
                )
        return RoutePlan(route=route)

    def verify(self, trace: Trace) -> None:
        if len(trace.samples) != 4 + 6 * len(self.legs):
            raise ValueError("Incomplete construction trip")
        placement = f"build:workbench:{self.home}:-3:2"
        zone = self.home
        for i, sample in enumerate(trace.samples):
            events = [["load", self.home]] if i == 0 else []
            if i >= 6 and i % 3 == 0:
                outward, away, back = self.legs[(i - 6) // 6]
                door, target = (outward, away) if zone == self.home else (back, self.home)
                if door not in trace.samples[i - 1].areas or dist(sample.position, (0, 0, 0)) > 0.02:
                    raise ValueError("Missed workshop door or wrong arrival")
                events = [["load", target], ["zone", zone, target, "ok"]]
                zone = target
            if (
                sample.actor != "player"
                or sample.zone != zone
                or sample.state_zone != zone
                or sample.events != events
                or (sample.camera == "rts") != (i in (1, 2))
                or sample.operations != ([placement] if i >= 2 else [])
                or sample.inventory != {self.currency: self.balance - (self.price if i >= 2 else 0)}
            ):
                raise ValueError(f"Construction state or payment mismatch at step {i}")


def tour(plan: GamePlan3D) -> Tour | None:
    """Only direct, unlocked spokes. Other layouts still need their own worker proof."""
    ledger, build = plan.ledger, plan.build
    if (
        not build
        or build.requires_defeat
        or not ledger
        or ledger.order
        or ledger.exchanges
        or ledger.rewards
        or ledger.recipes
        or len(ledger.resources) != 1
        or len(ledger.initial) != 1
        or plan.rts
        or plan.actions
        or plan.combat_zones
        or plan.player_combat
        or plan.asset_recipes
        or plan.progression
        or not 2 <= len(plan.zones) <= 3
    ):
        return None
    wallet = ledger.initial[0]
    currency = build.price.resource_id
    if (
        wallet.owner_id != "player"
        or len(wallet.items) != 1
        or wallet.items[0].resource_id != currency
        or ledger.resources[0].kind != "currency"
        or ledger.resources[0].resource_id != currency
        or wallet.items[0].quantity < build.price.quantity
    ):
        return None
    home = plan.start_zone_id
    wings = set(plan.zones) - {home}
    owners = {e.entity_id: e.zone_id for e in plan.entities if e.body == "trigger"}
    if (
        len(wings) != len(plan.zones) - 1
        or len(owners) != len(plan.entities)
        or {t.trigger_id for t in plan.transitions} != owners.keys()
        or len(owners) != len(plan.transitions)
        or len(owners) != 2 * len(wings)
        or any(t.requires_entity_id or t.requires_resource for t in plan.transitions)
    ):
        return None
    doors = {(owners[t.trigger_id], t.target_zone_id): t.trigger_id for t in plan.transitions}
    if any((home, w) not in doors or (w, home) not in doors for w in wings):
        return None
    legs = sorted((doors[home, w], w, doors[w, home]) for w in wings)
    return Tour(home, legs, currency, wallet.items[0].quantity, build.price.quantity,
                len(legs) == 1 and plan.counter_side == "right")
