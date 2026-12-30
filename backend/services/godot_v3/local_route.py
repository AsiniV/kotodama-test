"""Pre-publication H10 checks for local service and formation movement."""

from math import dist

from backend.services.godot_v3.route import PointerStep, RoutePlan, Step, Trace
from backend.services.local_profiles import Drink, Kitchen, Passage, Restock, Visit


def inputs(terms: Drink | Passage) -> RoutePlan:
    def key(action, ticks=10):
        return Step(action=action, ticks=ticks)

    if isinstance(terms, Passage):
        return RoutePlan(
            route=[
                key("interact"),
                PointerStep(action="drag", point=(-6.1, -1.6), end=(-4.9, 2.1), ticks=12),
                PointerStep(action="right", point=(3.0, 2.0), ticks=560),
            ]
        )
    cook = [key("move_left", 38), key("interact")]
    serve = [key("move_right", 38), key("move_up", 28), key("interact")]
    if isinstance(terms, Restock):
        return RoutePlan(
            route=[
                *cook,
                *serve,
                key("move_down", 28),
                *cook,  # try again with no ingredients
                key("move_right", 38),
                key("move_down", 28),
                key("interact"),
                key("move_up", 28),
                *cook,
                *serve,
                key("interact"),
            ]
        )
    build = [key("interact"), PointerStep(action="left", point=(2, -2.5), ticks=24), key("interact")]
    if isinstance(terms, Kitchen):
        return RoutePlan(route=[*build, *cook])
    hatch = [key("move_right", 60), key("interact", 24)]
    return RoutePlan(
        route=[
            *cook,
            key("move_right", 38),
            *hatch,
            key("move_left", 60),
            *build,
            *hatch,
            key("move_left", 60),
            key("interact", 24),
            *cook,
            *serve,
        ]
    )


def verify(terms: Drink | Passage, trace: Trace) -> None:
    samples = trace.samples
    if len(samples) != len(inputs(terms).route) + 1 or any(
        s.actor != "player" or s.zone != s.state_zone for s in samples
    ):
        raise ValueError("Incomplete local route or changed player")
    if isinstance(terms, Passage):
        start, top, selected, end = samples
        if (
            top.camera != "rts"
            or not selected.formation
            or not end.formation
            or selected.formation.selected != sorted(terms.workers)
            or end.formation.group != "completed"
            or end.formation.selected != selected.formation.selected
        ):
            raise ValueError("Failed to command the requested formation")
        before, after = selected.formation.bodies, end.formation.bodies
        if (
            before.get(terms.attendant) != after.get(terms.attendant)
            or terms.attendant not in after
            or any(
                worker not in before
                or worker not in after
                or before[worker][0] >= -3
                or dist(after[worker], (3, 2)) > 1.3
                for worker in terms.workers
            )
            or len({after[w] for w in terms.workers}) != 3
        ):
            raise ValueError("Invalid formation arrival")
        return

    # Compare every intermediate wallet and journal, including rejected actions.
    changes = {}
    wallet = {terms.ingredient: 1}
    journal = []
    if isinstance(terms, Restock):
        changes = {
            2: ("order:first:cooking", {terms.ingredient: 0}),
            4: ("order:first:ready", {terms.drink: 1}),
            5: ("order:first:served", {terms.drink: 0, "coins": terms.payment}),
            11: ("exchange:shop:1", {"coins": terms.payment - terms.refill_price, terms.ingredient: 1}),
            14: ("order:second:cooking", {terms.ingredient: 0}),
            16: ("order:second:ready", {terms.drink: 1}),
            17: (
                "order:second:served",
                {terms.drink: 0, "coins": terms.payment - terms.refill_price + terms.second_payment},
            ),
        }
    else:
        visit = isinstance(terms, Visit)
        funds = terms.material if visit else "coins"
        wallet[funds] = terms.cost if visit else terms.balance
        changes[8 if visit else 2] = (f"build:workbench:{terms.room}:1:-3", {funds: wallet[funds] - terms.cost})
        changes[15 if visit else 5] = ("order:cup:cooking", {terms.ingredient: 0})
        if visit:
            changes[17] = ("order:cup:ready", {terms.drink: 1})
            changes[18] = ("order:cup:served", {terms.drink: 0, "coins": terms.payment})
            if "hatch" not in samples[4].areas or "bar" not in samples[1].areas:
                raise ValueError("Missing physical contact at locked station or hatch")
    for i, sample in enumerate(samples):
        if i in changes:
            operation, items = changes[i]
            journal.append(operation)
            wallet.update(items)
        zone = terms.dungeon if isinstance(terms, Visit) and i in (11, 12) else terms.room
        if sample.zone != zone or sample.inventory != wallet or sample.operations != journal:
            raise ValueError(f"Incorrect service state at step {i}")
