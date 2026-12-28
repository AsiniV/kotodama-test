"""Bounded logical reachability for v3. Geometry, timing and combat odds belong to the worker.

Each edge represents one completed catalog action. A quest observes that edge
without minting resources, bypassing its price or causing a second journal entry.
"""

from collections import ChainMap, defaultdict, deque
from dataclasses import dataclass
from typing import NamedTuple

from backend.schemas.agent_schemas import (
    GameIRV3,
    GoalConditions3D,
    ModeState3D,
    ProgressionCheck3D,
    ResourceAmount3D,
    RuntimeFlag3D,
)

MAX_STATES = 4096
MAX_STEPS = 65_536
MAX_AMOUNT = 2_147_483_647

Fact = tuple[str, str]
Balance = tuple[str, str, int]


class _State(NamedTuple):
    location: ModeState3D
    inventory: frozenset[Balance]
    facts: frozenset[Fact]
    benches: int


@dataclass(frozen=True)
class _Action:
    event: Fact
    target: ModeState3D | None = None
    needs: Fact | None = None
    hold: ResourceAmount3D | None = None
    debit: tuple[Balance, ...] = ()
    credit: tuple[Balance, ...] = ()
    once: bool = False
    actors: tuple[str, ...] = ()  # At least one of these actors must still be alive.
    rewards: tuple[Fact, ...] = ()


def _bundle(owner, items):
    return tuple((owner, item.resource_id, item.quantity) for item in items)


def _catalog(ir: GameIRV3, reached: set[ModeState3D]) -> dict[ModeState3D, list[_Action]]:
    """Project H06/H13/H14/H18/H23/H25 into the same zone and mode graph as the builder."""
    graph, ledger, hero = ir.mode_graph, ir.ledger, ir.player_id
    modes = {m.mode_id: m for m in graph.modes}
    actions = defaultdict(list)
    for edge in graph.transitions:
        if edge.condition is False:
            continue
        guard = edge.condition
        need = ("token", guard.flag) if isinstance(guard, RuntimeFlag3D) else None
        if ir.build and ir.build.requires_defeat and "build" in modes[edge.target.mode_id].allowed_actions:
            need = ("defeated", ir.build.requires_defeat)
        actions[edge.source].append(
            _Action(
                ("entered", edge.trigger_id),
                target=edge.target,
                needs=need,
                hold=guard if isinstance(guard, ResourceAmount3D) else None,
            )
        )

    local = defaultdict(list)
    for entity in ir.entities:
        local[entity.zone_id].append(entity)
    workers = [e.entity_id for e in ir.entities if e.components.brain == "worker"]
    order = ledger.order if ledger else None
    recipe = next(r for r in ledger.recipes if r.recipe_id == order.recipe_id) if order else None
    offers = {e.entity_id: e for e in ledger.exchanges} if ledger else {}
    locks = {}
    rules = defaultdict(list)
    for rule in ledger.rewards if ledger else ():
        key = rule.when.source_id
        rules[rule.when.event, key].append(rule)
        if rule.then.command == "equip":
            locks[key] = ("served", order.order_id)
        elif rule.then.command == "unlock":
            locks[rule.then.exchange_id] = ("reward", rule.rule_id)

    def loot(enemy):
        # H18 rejects cycles and multiple producers of the same loot before search.
        pending = [("defeated", enemy)]
        facts, credit = [], []
        while pending:
            for rule in rules[pending.pop()]:
                facts.append(("reward", rule.rule_id))
                if rule.then.command == "grant":
                    credit.extend(_bundle(hero, [rule.then]))
                    pending.append(("granted", rule.then.resource_id))
        return tuple(facts), tuple(credit)

    for state in reached:
        room = local[state.zone_id]
        mode = modes[state.mode_id]
        direct = mode.controls == "character"
        allowed = mode.allowed_actions
        add = actions[state].append
        if "build" in allowed and ir.build:
            price = _bundle(hero, [ir.build.price])
            add(_Action(("built", ir.build.object_id), debit=price))
            add(_Action(("removed", ir.build.object_id), credit=price))

        allies, enemies = [], []
        for e in room:
            c = e.components
            if c.combat and c.visible and c.combat.team == ir.player_combat.team:
                allies.append(e)
            elif c.combat and c.combat.team != ir.player_combat.team:
                enemies.append(e)
            if not direct or "interact" not in allowed:
                continue
            key = e.entity_id
            if grant := c.interactable:
                add(_Action(("token", key), credit=((hero, grant.token_id, 1),), once=grant.one_shot, actors=(key,)))
            if offer := offers.get(key):
                add(
                    _Action(
                        ("exchanged", key),
                        needs=locks.get(key),
                        once=key in locks,
                        actors=(key,),
                        debit=_bundle(offer.source_id, offer.price),
                        credit=_bundle(offer.recipient_id, offer.grant),
                    )
                )
            if order and key == order.station_id:
                cook = order.worker_id or (workers[0] if workers else None)
                add(
                    _Action(
                        ("cooked", order.order_id),
                        once=True,
                        actors=(cook,) if cook else (),
                        debit=_bundle(hero, recipe.ingredients),
                        credit=((hero, recipe.product_id, 1),),
                    )
                )
            if order and key == order.customer_id:
                add(
                    _Action(
                        ("served", order.order_id),
                        needs=("cooked", order.order_id),
                        once=True,
                        actors=(key,),
                        debit=((hero, recipe.product_id, 1),),
                        credit=_bundle(hero, [order.payment]),
                    )
                )
        if "select" in allowed:
            for ally in allies:
                add(_Action(("selected", ally.entity_id), actors=(ally.entity_id,)))
        if "attack" in allowed:
            armed = tuple(e.entity_id for e in allies if e.components.brain == "worker" and e.components.combat.melee)
            for enemy in enemies:
                if (direct and ir.player_combat.melee) or (not direct and armed and enemy.components.visible):
                    rewards, credit = loot(enemy.entity_id)
                    add(
                        _Action(
                            ("defeated", enemy.entity_id),
                            once=True,
                            actors=() if direct else armed,
                            rewards=rewards,
                            credit=credit,
                        )
                    )
            threats = tuple(e.entity_id for e in enemies if e.components.brain == "enemy")
            if threats:
                for ally in allies:
                    if ally.components.brain == "worker":
                        add(_Action(("worker_lost", ally.entity_id), once=True, actors=threats))
    return actions


def _check_bindings(ir, reached, catalog):
    """Reject dangling IDs before trying to explain an impossible playthrough."""
    goal = ir.progression
    tokens = {e.entity_id: e.components.interactable for e in ir.entities if e.components.interactable}
    resources = {r.resource_id for r in ir.ledger.resources} if ir.ledger else set()
    resources.update(t.token_id for t in tokens.values())
    for edge in ir.mode_graph.transitions:
        cond = edge.condition
        if isinstance(cond, ResourceAmount3D) and cond.resource_id not in resources:
            raise ValueError(f"Door {edge.trigger_id} requires unknown resource {cond.resource_id}")
        if isinstance(cond, RuntimeFlag3D) and (cond.flag not in tokens or not tokens[cond.flag].one_shot):
            raise ValueError(f"Door {edge.trigger_id} requires unknown one-shot grant {cond.flag}")
    if not goal:
        return
    workers = {e.entity_id for e in ir.entities if e.components.brain == "worker"}
    events = {(s.mode_id, a.event) for s in reached for a in catalog[s]}
    ids = set()
    for q in goal.quests:
        if q.quest_id in ids:
            raise ValueError(f"Duplicate quest {q.quest_id}")
        ids.add(q.quest_id)
        effect = q.effect
        if (q.mode_id, (effect.event, effect.source_id)) not in events:
            raise ValueError(f"Quest {q.quest_id} needs {q.mode_id} effect {effect.event} at {effect.source_id}")
    if not ids and not goal.final.model_dump(exclude={"phrase"}, exclude_defaults=True):
        raise ValueError("Provide a final condition or mandatory quests")
    conditions = [(q.quest_id, q.when) for q in goal.quests]
    for key, cond in [*conditions, ("final", goal.final)]:
        if cond.at and not any(_at(s, cond.at) for s in reached):
            raise ValueError(f"{key} requires inaccessible state {cond.at.zone_id}/{cond.at.mode_id}")
        if cond.built and (not ir.build or ir.build.object_id != cond.built):
            raise ValueError(f"{key} requires unknown building {cond.built}")
        missing = (set(cond.quests) - ids) | (set(cond.workers_alive) - workers)
        missing.update(r.resource_id for r in cond.resources if r.resource_id not in resources)
        if missing:
            raise ValueError(f"{key} requires unknown IDs {sorted(missing)}")
        if len({r.resource_id for r in cond.resources}) != len(cond.resources):
            raise ValueError(f"{key} has duplicate resource amounts")


def _at(state, goal):
    return state.zone_id == goal.zone_id and goal.mode_id in (None, state.mode_id)


def _missing(cond: GoalConditions3D, state: _State, stock, hero):
    if cond.at and not _at(state.location, cond.at):
        yield cond.at.zone_id
        if cond.at.mode_id:
            yield cond.at.mode_id
    if cond.built and not state.benches:
        yield cond.built
    for key in cond.workers_alive:
        if ("worker_lost", key) in state.facts:
            yield key
    for key in cond.quests:
        if ("quest", key) not in state.facts:
            yield key
    for item in cond.resources:
        if stock.get((hero, item.resource_id), 0) < item.quantity:
            yield item.resource_id


def _apply(action: _Action, state: _State, stock, hero, ticket, blocked):
    """Return the new balances or record the first unmet dependency of this action."""
    event, _ = action.event
    if (action.once and action.event in state.facts) or (event == "removed" and not state.benches):
        return None
    if action.needs and action.needs not in state.facts:
        blocked.add(action.needs[1])
        return None
    if action.actors and all(
        ("worker_lost", a) in state.facts or ("defeated", a) in state.facts for a in action.actors
    ):
        blocked.update(action.actors)
        return None
    if action.hold and stock.get((hero, action.hold.resource_id), 0) < action.hold.quantity:
        blocked.add(action.hold.resource_id)
        return None
    if not action.debit and not action.credit:
        return state.inventory

    # Stage the whole price before credits. ChainMap.copy only copies overrides,
    # including zero balances, so immutable starting accounts are shared by all nodes.
    after = stock.copy()
    for owner, key, amount in action.debit:
        if after.get((owner, key), 0) < amount:
            blocked.add(key)
            return None
        after[owner, key] -= amount
    for owner, key, amount in action.credit:
        after[owner, key] = after.get((owner, key), 0) + amount
        if after[owner, key] > MAX_AMOUNT:
            blocked.add(key)
            return None
    if event == "exchanged" and ticket:
        order_id, product = ticket
        if ("cooked", order_id) in state.facts and ("served", order_id) not in state.facts and not after[hero, product]:
            blocked.add(product)
            return None
    changes, initial = after.maps
    return frozenset((o, k, n) for (o, k), n in changes.items() if n != initial.get((o, k), 0))


def check_progression(ir: GameIRV3, reached: set[ModeState3D]) -> ProgressionCheck3D:
    """BFS on exact balances and journal facts. Only exhaustion proves a deadlock."""
    if not ir.mode_graph:
        raise ValueError("Progression needs a mode graph")
    graph, goal, hero = ir.mode_graph, ir.progression, ir.player_id
    catalog = _catalog(ir, reached)
    _check_bindings(ir, reached, catalog)
    quests = defaultdict(list)
    required = set()
    for q in goal.quests if goal else ():
        required.add(("quest", q.quest_id))
        quests[q.mode_id, (q.effect.event, q.effect.source_id)].append(q)
    visits = defaultdict(set)
    for g in graph.required_goals:
        key = (f"visit:{g.mode_id or ''}", g.zone_id)
        required.add(key)
        for s in reached:
            if _at(s, g):
                visits[s].add(key)

    initial = ir.ledger.initial if ir.ledger else []
    base = {(inv.owner_id, item.resource_id): item.quantity for inv in initial for item in inv.items}
    ticket = None
    if ir.ledger and (order := ir.ledger.order):
        product = next(r.product_id for r in ir.ledger.recipes if r.recipe_id == order.recipe_id)
        ticket = order.order_id, product
    start = ModeState3D(zone_id=ir.start_zone_id, mode_id=graph.start_mode_id)
    root = _State(start, frozenset(), frozenset(visits[start]), 0)
    parents = {root: None}
    queue = deque([root])
    blocked = defaultdict(set)
    steps = 0
    limited = False
    best = None

    while queue:
        state = queue.popleft()
        here, inventory, facts, benches = state
        stock = ChainMap({(o, k): n for o, k, n in inventory}, base)
        missing = {key for _, key in required - facts}
        if goal:
            missing.update(_missing(goal.final, state, stock, hero))
        if not missing:
            trace = []
            while parents[state]:
                state, label = parents[state]
                trace.append(label)
            return ProgressionCheck3D(
                status="reachable",
                runtime_check_required=False,
                explored=len(parents),
                dependency_ids=[],
                witness=trace[::-1],
            )
        if best is None or len(missing) < len(best):
            best = missing
        # A goal already in the queue is a witness even if expanding a sibling hit the limit.
        if limited:
            continue
        for action in catalog[here]:
            if steps >= MAX_STEPS:
                limited = True
                break
            steps += 1
            event, source = action.event
            updated = _apply(action, state, stock, hero, ticket, blocked[action.event])
            if updated is None:
                continue
            target = action.target or here
            earned = visits[target].union(action.rewards)
            if action.once:
                earned.add(action.event)
            for q in quests[here.mode_id, action.event]:
                unmet = set(_missing(q.when, state, stock, hero))
                if unmet:
                    blocked["quest", q.quest_id].update(unmet)
                else:
                    earned.add(("quest", q.quest_id))
            nxt = _State(target, updated, facts | earned, benches + (event == "built") - (event == "removed"))
            if nxt in parents:
                continue
            if len(parents) >= MAX_STATES:
                limited = True
                break
            parents[nxt] = (state, f"{here.mode_id}:{event}:{source}")
            queue.append(nxt)

    # Report the remaining objectives and their producers, not every failed
    # purchase or closed door seen on a discarded branch.
    ids = set(best)
    for q in goal.quests if goal else ():
        if q.quest_id in best:
            ids.add(q.effect.source_id)
            ids.update(blocked["quest", q.quest_id])
    for actions in catalog.values():
        for action in actions:
            if (action.target and action.target.zone_id in best) or any(k in best for _, k, _ in action.credit):
                ids.add(action.event[1])
    for (_, source), dependencies in blocked.items():
        if source in ids:
            ids.update(dependencies)
    return ProgressionCheck3D(
        status="unknown" if limited else "deadlock",
        runtime_check_required=limited,
        explored=len(parents),
        dependency_ids=sorted(ids),
        witness=[],
    )
