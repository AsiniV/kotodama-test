"""H46 verdicts use the frozen corpus and observations, never a generated plan or its playtest."""

import math
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass, field
from itertools import pairwise

from .corpus import Case, Checkpoint, inputs
from .worker import Observation


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


@dataclass
class State:
    zone: str = ""
    mode: str = ""
    order: str = ""
    damage: int | None = None
    wallet: Counter = field(default_factory=Counter)
    journal: list = field(default_factory=list)
    health: dict = field(default_factory=dict)
    bench: dict = field(default_factory=dict)
    crew: list = field(default_factory=list)


def checkpoints(case):
    """Expand sparse deltas at fixed input boundaries. Unspecified steps must preserve state."""
    expected = State()
    steps = {step.at: step for step in case.steps}
    for i in range(len(case.route) + 1):
        point = steps.get(i, Checkpoint(at=i, event="idle"))
        kind, *args = point.event.split()
        if kind == "load":
            expected.zone = args[0]
        if kind == "cross":
            expected.zone = args[1]
        if kind == "select":
            expected.crew = sorted(args)
        expected.mode = point.mode or expected.mode
        expected.damage = point.damage or expected.damage
        expected.health.update(point.hp)
        expected.wallet.update(point.delta)
        for op in point.ops:
            expected.journal.append(op)
            if op.startswith("order:"):
                expected.order = op.split(":")[-1]
            if op.startswith("build:"):
                _, _, zone, x, z = op.split(":")
                expected.bench[op] = (int(x) + 1, int(z) + 0.5)
            if op.startswith("remove_build:"):
                expected.bench.pop(op.split(":", 1)[1].rsplit(":", 1)[0])
        yield point, deepcopy(expected)


def check_state(state, zone, mode, wallet, journal, order, health):
    require((zone, mode) == (state.zone, state.mode), "zone or mode")
    require(all(type(n) is int and n >= 0 for n in wallet.values()) and Counter(wallet) == state.wallet, "wallet")
    require(list(journal) == state.journal, "operation order")
    if state.order:
        require(order == state.order, "order status")
    if state.health:
        require(health.get("player", 0) > 0 and state.health.items() <= health.items(), "health")


def squad(kind, args, crew, view, previous, goal, events):
    require(view.selected == crew and len(set(crew)) == 3, "selection")
    if kind == "select":
        require(not events and all(k in view.bodies for k in crew), "unexpected selection events")
        return
    if kind == "defend":
        require(view.group == "victory", "defense")
        require(
            events
            and events[-1][0:2] == ["defeat", args[0]]
            and events[-1][2] in crew
            and events[-1][3:] == ["defeat:" + args[0]],
            "squad defeat",
        )
        require(
            all(e[0] == "hit" for e in events[:-1]) and {e[2] for e in events[:-1] if e[1] == args[0]} == set(crew),
            "squad hits",
        )
        return
    require(view.group == "completed", "group order")
    ends = {view.bodies[k] for k in crew}
    require(len(ends) == 3 and all(math.dist(p, goal) <= 1.3 for p in ends), "formation")
    for key in crew + (args if kind == "passage" else []):
        path = [previous.bodies[key], *view.paths[key], view.bodies[key]]
        require(len(path) > 20 and max(math.dist(a, b) for a, b in pairwise(path)) < 0.06, "discontinuous path")
        if key not in crew:
            require(all(math.dist(p, path[0]) < 0.01 for p in path), "unselected unit moved")
        else:
            require(math.dist(path[0], path[-1]) > 1, "stationary selection")
            if kind == "passage":
                require(sum(abs(x + 1.8) < 0.02 for x, _ in view.bodies.values()) >= 2, "missing barrier")
                require(path[0][0] < -3 and all(1.65 <= z <= 2.35 for x, z in path if abs(x + 1.8) <= 0.25), "obstacle")
    if kind == "arrive":
        require(events and all(e[0] == "hit" and e[2] == "raider" and e[1] in crew for e in events), "gate")
    else:
        require(not events, "unexpected combat")


def check_events(point, state, sample, previous, view, prior_view, action):
    kind, *args = point.event.split()
    events = []
    if kind in {"select", "arrive", "defend", "passage"}:
        squad(kind, args, state.crew, view, prior_view, getattr(action, "point", None), sample.events)
        return
    if kind in {"touch", "grant", "cross", "switch", "locked", "refuse"}:
        require(args[0] in previous.areas and action.action == "interact", "missing physical overlap")
    if kind in {"load", "resume"}:
        events = [["load", args[0]]]
        if kind == "resume":
            require(
                view.loaded == "loaded"
                and prior_view.loaded == "new"
                and view.solid == prior_view.solid
                and 0 < view.remaining < prior_view.remaining < 20000
                and prior_view.remaining - view.remaining < 1200,
                "active save",
            )
    elif kind in {"touch", "grant", "refuse"}:
        if kind == "grant":
            events.append(["grant", args[0], "player", "grant_token", args[1], point.ops[0]])
        events.append(["target", args[0], "player"])
        if state.mode == "isometric":
            require(args[0] in previous.contacts, "counter collision")
        else:
            events.append(["input", "walk", "interact"])
        if kind == "refuse":
            require("Missing ingredients" in view.feedback, "missing refusal")
    elif kind == "cross":
        events = [["load", args[1]], ["zone", previous.zone, args[1], "ok"]]
        if len(args) == 3:
            events.append(["hit", "player", args[2], "1", "23"])
    elif kind == "kill":
        enemy = args[0]
        events = [
            ["hit", enemy, "player", str(state.damage), "0"],
            ["defeat", enemy, "player", "defeat:" + enemy],
            ["input", "combat", "attack"],
        ]
        require(sample.economy.causes.get("reward:drop") == "defeat:" + enemy, "loot cause")
    elif kind == "miss":
        events = [["input", "combat", "attack"]]
    elif kind == "return":
        require(args[0] in sample.areas, "return to station")
    elif kind == "blocked":
        require(math.dist(view.bodies[args[0]], action.point) <= 0.7, "wrong exit")
    elif kind not in {"idle", "walk", "ready", "switch", "locked", "place", "remove", "empty", "occupied"}:
        raise ValueError("unknown checkpoint")
    require(sample.events == events, "SignalBus order")
    require(
        view.builds == {"blocked": ["blocked"], "place": ["ok"], "occupied": ["occupied"]}.get(kind, []),
        "construction response",
    )


def verify(case: Case, observed: Observation, pid: str):
    tape = inputs(case.route)
    trace, views = observed.trace, observed.views
    require(
        trace.scene == "res://scenes/room_3d.tscn"
        and trace.display == "X11"
        and trace.time_scales == [1]
        and not trace.trailing_events,
        "environment",
    )
    require(
        [(s.action, s.ticks) for s in trace.samples] == [("", 0)] + [(s.action, s.ticks) for s in tape.route]
        and len(views) == len(trace.samples),
        "incomplete input",
    )
    require(views[0].loaded == "new", "stale session")
    cook = next((p.working for p in case.steps if p.working), None)
    for point, state in checkpoints(case):
        i = point.at
        s, v = trace.samples[i], views[i]
        before, prior = trace.samples[i - 1], views[i - 1]
        try:
            require(
                v.world == pid
                and s.actor == "player"
                and s.zone == s.state_zone
                and math.dist(v.bodies["player"], s.position[::2]) < 0.01,
                "identity or position",
            )
            if s.action.startswith("move_"):
                distance = math.dist(before.position[::2], s.position[::2])
                require(s.zone == before.zone and 0.5 < distance <= s.ticks * 0.051, "movement")
            e = s.economy
            check_state(state, s.zone, v.mode, s.inventory, s.operations, v.order, e.health if e else {})
            if state.damage:
                require(e and e.damage == state.damage, "weapon damage")
                for reward in ("reward:equip", "reward:arm"):
                    if reward in s.operations:
                        require(e.causes.get(reward) == "exchange:shop:1", "weapon cause")
            if e and state.order:
                require(e.order == v.order, "inconsistent order")
            if cook:
                require(v.cook == cook and e and e.health.get(cook, 0) > 0, "worker identity")
            if point.working:
                require(v.working and math.dist(v.bodies[cook], v.bodies["bar"]) <= 1.5, "worker off duty")
            if state.mode in {"rts", "sandbox", "isometric", "follow"}:
                require(s.camera == ("rts" if state.mode in {"rts", "sandbox"} else state.mode), "camera")
            if state.crew and e:
                require(all(e.health[k] > 0 for k in state.crew), "missing survivor")
            require(
                v.solid == {k: pos for k, pos in state.bench.items() if k.split(":")[2] == s.zone}, "solid construction"
            )
            check_events(point, state, s, before, v, prior, tape.route[i - 1])
        except (ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
            raise ValueError(f"step {i}: {exc}") from exc


def media(case, observed):
    views = observed.views
    if not views or len(views) != len(case.route) + 1 or len(observed.frames) != 2:
        return False
    if any("player" not in v.visible for v in views):
        return False
    if "hud" in case.media:
        # A player may try the locked door before visiting the token owner.
        if len(observed.trace.samples) != len(views):
            return False
        for sample, (_, state) in zip(observed.trace.samples, checkpoints(case), strict=True):
            if sample.hud != f"Tokens: {state.wallet.total()}":
                return False
    if "bench" in case.media and not any(v.solid for v in views):
        return False
    if "squad" in case.media and not any(len(set(v.selected) & set(v.visible)) == 3 for v in views):
        return False
    audio = set(case.media) & {"coin", "hit", "place", "cafe", "battle"}
    if not audio <= observed.audio.keys() or len(
        {observed.audio[name] for name in audio if len(observed.audio[name]) == 64}
    ) != len(audio):
        return False
    for p in case.steps:
        v = views[p.at]
        if (p.quiet and v.sounds) or (p.cue and v.sounds != [p.cue]) or (p.theme and v.themes != [p.theme]):
            return False
        if p.clip and len(set(v.clips.get(p.clip, []))) < 2:
            return False
    return True
