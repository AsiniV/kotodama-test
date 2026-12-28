"""Acceptance route for the two-room cafe profile. The driver receives only key presses."""

from math import dist

from backend.schemas.agent_schemas import CafeLoop3D
from backend.services.godot_v3.route import RoutePlan, Step, Trace


def inputs(*, buy: bool = True) -> RoutePlan:
    # Each leg starts or ends on a room axis. 3 m/s at 60 Hz.
    route = [
        ("move_left", 38),
        ("interact", 8),  # start cooking
        ("move_right", 38),
        ("move_up", 28),
        ("interact", 8),  # serve
        ("move_down", 56),
    ]
    if buy:
        route.append(("interact", 8))
    route += [
        ("move_up", 28),
        ("move_right", 60),
        ("interact", 90),  # hatch, wait for pursuit
        ("attack", 10),
        ("move_left", 60),
        ("interact", 30),  # stairs
        ("move_left", 38),
        ("move_up", 48),
        ("interact", 8),
        ("interact", 8),  # new recipe, retry
    ]
    return RoutePlan(route=[Step(action=key, ticks=ticks) for key, ticks in route])


def verify(c: CafeLoop3D, trace: Trace) -> None:
    """Check all balances, including intermediate and retry steps, against the pre-build terms."""
    samples = trace.samples
    if len(samples) != 18:
        raise ValueError("Incomplete cafe route")
    defeat = f"defeat:{c.enemy}"
    journal = [
        "order:cup:cooking",
        "order:cup:ready",
        "order:cup:served",
        "exchange:shop:1",
        "reward:arm",
        defeat,
        "reward:drop",
        "reward:learn",
        "exchange:menu:1",
    ]
    causes = {"reward:arm": "exchange:shop:1", "reward:drop": defeat, "reward:learn": "reward:drop"}
    # New commitments only at the specified input boundaries. No payout on arrival or retry.
    inventory = {c.ingredient: 1}
    status, count = "requested", 0
    for i, s in enumerate(samples):
        if i == 2:
            inventory[c.ingredient] = 0
            status, count = "cooking", 1
        elif i == 4:
            inventory[c.drink] = 1
            status, count = "ready", 2
        elif i == 5:
            inventory.update({c.drink: 0, "coins": c.payment})
            status, count = "served", 3
        elif i == 7:
            inventory.update({"coins": c.payment - c.price, c.weapon: 1})
            count = 5
        elif i == 11:
            inventory[c.loot] = 1
            count = 8
        elif i == 16:
            inventory.update({c.loot: 0, c.recipe: 1})
            count = 9

        zone = c.dungeon if 10 <= i <= 12 else c.cafe
        if s.actor != "player" or s.zone != zone or s.state_zone != zone:
            raise ValueError(f"Cafe zone or player mismatch at step {i}")
        e = s.economy
        if not e or e.order != status:
            raise ValueError(f"Cafe order mismatch at step {i}")
        if s.inventory != inventory or s.operations != journal[:count]:
            raise ValueError(f"Cafe balance or loot journal mismatch at step {i}")
        if e.causes != {key: value for key, value in causes.items() if key in s.operations}:
            raise ValueError(f"Incorrect reward cause at step {i}")
        if e.damage != (6 if i >= 7 else 2) or e.health != {
            "player": 23 if i >= 10 else 24,
            c.enemy: 0 if i >= 11 else 6,
        }:
            raise ValueError(f"Incorrect equipped damage or health at step {i}")
        if f"coins  {inventory.get('coins', 0)}" not in s.hud or f"Attack  {e.damage}" not in s.hud:
            raise ValueError(f"Cafe HUD mismatch at step {i}")
        if i < 11 and f"Find {c.loot}" not in s.hud:
            raise ValueError("Missing locked recipe")
        if (f"Recipe unlocked    {c.recipe}" in s.hud) != (i >= 13):
            raise ValueError(f"Recipe not bound to return at step {i}")

    events = [[["load", c.cafe]]] + [[] for _ in samples[1:]]
    for i, owner in [(2, "bar"), (5, "guest"), (7, "shop"), (16, "menu"), (17, "menu")]:
        if owner not in samples[i - 1].areas:
            raise ValueError(f"Missing interaction area at {owner}")
        events[i] = [["target", owner, "player"], ["input", "walk", "interact"]]
    for i, door, source, target in [(10, "hatch", c.cafe, c.dungeon), (13, "stairs", c.dungeon, c.cafe)]:
        if door not in samples[i - 1].areas or dist(samples[i].position, (0, 0, 0)) > 0.02:
            raise ValueError(f"Invalid cafe crossing at {door}")
        events[i] = [["load", target], ["zone", source, target, "ok"]]
    events[10].append(["hit", "player", c.enemy, "1", "23"])
    events[11] = [
        ["hit", c.enemy, "player", "6", "0"],
        ["defeat", c.enemy, "player", defeat],
        ["input", "combat", "attack"],
    ]
    if events != [s.events for s in samples]:
        raise ValueError("Incorrect cafe interaction, hit or transition")
