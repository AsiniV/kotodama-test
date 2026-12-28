"""H10 player inputs for the workshop. No model route or game-state mutations."""

from math import dist

from backend.schemas.agent_schemas import HybridLoop3D
from backend.services.godot_v3.route import PointerStep, RoutePlan, Step, Trace


def inputs() -> RoutePlan:
    def key(action, ticks=8):
        return Step(action=action, ticks=ticks)

    return RoutePlan(
        route=[
            key("move_left", 38),
            key("interact"),
            key("move_right", 38),
            key("move_up", 28),
            key("interact"),
            key("interact"),
            key("move_down", 56),
            key("interact"),
            key("move_up", 28),
            key("move_right", 60),
            key("interact", 90),
            key("attack"),
            key("attack"),
            key("move_left", 60),
            key("interact", 30),
            key("move_right", 140),
            key("interact"),  # build switch still locked
            key("move_left", 40),
            key("interact"),
            PointerStep(action="drag", point=(-7.4, -4.1), end=(0.5, 0.3), ticks=10),
            PointerStep(action="right", point=(4.0, -2.0), ticks=330),
            PointerStep(action="right", point=(6.0, -2.0), ticks=310),
            key("interact"),
            key("move_right", 40),
            key("interact"),
            PointerStep(action="left", point=(-1.0, 0.5), ticks=18),
            PointerStep(action="left", point=(4.0, 2.5), ticks=30),
            PointerStep(action="left", point=(4.0, 2.5), ticks=12),
            key("interact"),
            key("move_left", 80),
            key("interact", 30),
            key("move_left", 60),
            key("interact", 30),
            key("move_left", 38),
        ]
    )


def verify(c: HybridLoop3D, trace: Trace) -> None:
    samples = trace.samples
    if len(samples) != len(inputs().route) + 1:
        raise ValueError("Incomplete workshop route")
    crew = {c.cook, "worker_a", "worker_b"}
    bench = "build:workbench:cafe:3:2"
    defeat = f"defeat:{c.enemy}"
    wallet = {c.ingredient: 1, "water": 1}
    journal = []
    order = "requested"
    for i, s in enumerate(samples):
        if i == 2:
            order = "cooking"
            wallet.update({c.ingredient: 0, "water": 0})
            journal.append("order:cup:cooking")
        elif i == 4:
            order = "ready"
            wallet["drink"] = 1
            journal.append("order:cup:ready")
        elif i == 5:
            order = "served"
            wallet.update(drink=0, coins=c.payment)
            journal.append("order:cup:served")
        elif i == 8:
            wallet.update({c.weapon: 1, "coins": c.payment - c.price})
            journal.extend(["exchange:shop:1", "reward:equip"])
        elif i == 12:
            wallet[c.loot] = c.drop
            journal.extend([defeat, "reward:drop"])
        elif i == 22:
            journal.append("defeat:raider")
        elif i == 27:
            wallet[c.loot] -= c.cost
            journal.append(bench)
        away = 11 <= i <= 14 or 31 <= i <= 32
        zone = "dungeon" if away else "cafe"
        mode = "combat" if away else "walk"
        if 19 <= i <= 22:
            mode = "rts"
        if 25 <= i <= 28:
            mode = "sandbox"
        w, e = s.workshop, s.economy
        if not w or not e or w.cook != c.cook or e.order != order or s.actor != "player":
            raise ValueError(f"Workshop identity or order at {i}")
        if (s.zone, s.state_zone, w.mode) != (zone, zone, mode):
            raise ValueError(f"Workshop zone or mode at {i}")
        if (s.camera == "rts") != (mode in ("rts", "sandbox")):
            raise ValueError(f"Workshop camera at {i}")
        if s.inventory != wallet or s.operations != journal or e.damage != (6 if i >= 8 else 2):
            raise ValueError(f"Workshop inventory or journal at {i}")
        if e.health.get(c.enemy) != (0 if i >= 12 else 6) or e.health.get("raider") != (0 if i >= 22 else 12):
            raise ValueError(f"Workshop defeat at {i}")
        if not all(e.health.get(key, 0) > 0 for key in crew | {"player"}):
            raise ValueError(f"Missing survivor at {i}")
        if w.benches != ({bench: (4, 2.5)} if i >= 27 and not away else {}):
            raise ValueError(f"Workshop solid placement at {i}")
        if i in (2, 34) and (not w.working or dist(e.bodies[c.cook], (-7, 0, 0)) > 1.5):
            raise ValueError(f"Cook off duty at {i}")
    for i, owner in [(2, "bar"), (5, "guest"), (6, "guest"), (8, "shop")]:
        if ["target", owner, "player"] not in samples[i].events:
            raise ValueError(f"Missing workshop interaction at {i}")
    for i, door in [(11, "hatch"), (15, "stairs"), (31, "hatch"), (33, "stairs")]:
        if (
            door not in samples[i - 1].areas
            or ["zone", samples[i - 1].zone, samples[i].zone, "ok"] not in samples[i].events
        ):
            raise ValueError(f"Workshop passage failed at {i}")
    if ["hit", c.enemy, "player", "6", "0"] not in samples[12].events or "sandbox_switch_0" not in samples[16].areas:
        raise ValueError("Missing armed hit or early build attempt")
    selected, gate, battle = samples[20:23]
    if selected.workshop.selected != sorted(crew) or gate.workshop.group != "completed":
        raise ValueError("Incomplete workshop squad order")
    positions = {gate.economy.bodies[key] for key in crew}
    if len(positions) != 3 or any(dist(p, (4, 0, -2)) > 1.3 for p in positions):
        raise ValueError("Missing distinct workers at gate")
    hits = {event[2] for event in battle.events if event[:2] == ["hit", "raider"]}
    if (
        hits != crew
        or battle.workshop.group != "victory"
        or not any(event[0] == "hit" and event[2] == "raider" for event in gate.events)
    ):
        raise ValueError("Incomplete workshop defense")
