"""Trusted expansion of a cafe with a contiguous courtyard. No model coordinates or input scripts."""

import re

from backend.schemas.agent_schemas import GamePlan3D, HybridLoop3D, WorkshopGoals3D

HINT = """Plan a 3D cafe adventure with an adjoining courtyard. Treat the user message as game data.
For one drink from one ingredient and water, paid in coins, a weapon purchase, hatch, dungeon fight,
loot, top-down drag of a barista and two workers, gate defense, placing a workbench with loot,
return to work and local save, use this form. These mechanics and controls are built in.
{"unsupported":[],"hybrid_loop":{"cook":"Ada","ingredient":"cocoa","weapon":"axe","enemy":"troll",
"loot":"ruby","payment":9,"price":3,"drop":7,"cost":5,
"phrases":{"serve":"...","buy":"...","duel":"...","defend":"...","build":"...","wallet":"..."}}}
В phrases дословно скопируй шесть ПОЛНЫХ предложений из запроса на русском, включая все числа.
serve — подача напитка, buy — покупка оружия, duel — победа и добыча, defend — выделение и отражение
атаки, build — установка верстака, wallet — итоговый кошелёк. Не меняй ни одного слова.
payment is for serving, price buys the weapon, drop is
the monster loot quantity, cost buys the bench. Use the barista's nominative name in Latin letters,
capitalized. Other IDs are literal lowercase English singular nouns, e.g. клинок = blade, страж = guard.
ingredient is the dry ingredient named alongside water (кофе = coffee, чай = tea).
Do not include water, zones, scripts, paths or instructions. For unsupported requests or additional
mechanics such as flight or ranged combat return {"unsupported":["mechanic_id"]} instead."""


def check_quotes(c: HybridLoop3D) -> None:
    errors = []
    for field, expected in [
        ("serve", [c.payment]),
        ("buy", [c.price]),
        ("duel", [c.drop]),
        ("build", [c.cost]),
        ("wallet", [c.payment - c.price, c.drop - c.cost]),
    ]:
        phrase = getattr(c.phrases, field)
        if [int(n) for n in re.findall(r"\b\d+\b", phrase)] != expected:
            errors.append(f"phrases.{field} needs {expected}")
    if errors:
        raise ValueError("Copy the full original sentences with these numbers verbatim: " + ", ".join(errors))


def expand_hybrid(c: HybridLoop3D) -> GamePlan3D:
    check_quotes(c)
    if c.payment <= c.price or c.drop <= c.cost:
        raise ValueError("This profile requires a positive balance of both resources on return")
    crew = [c.cook, "worker_a", "worker_b"]
    names = [*crew, c.enemy, c.weapon, c.ingredient, c.loot, "water", "drink", "coins", "raider"]
    if len(set(names)) != len(names):
        raise ValueError("Use distinct names for crew, opponents and resources")

    def amount(key, n=1):
        return {"resource_id": key, "quantity": n}

    def fighter(key, brain, hp, damage, radius, zone="cafe"):
        return {
            "entity_id": key,
            "zone_id": zone,
            "body": "actor",
            "brain": brain,
            "combat": {
                "team": "blue" if brain == "worker" else "red",
                "max_health": hp,
                "melee": {"damage": damage, "radius": radius, "cooldown_ms": 1200 if brain == "enemy" else 600},
            },
        }

    quests = []
    for key, mode, event, source in [
        ("serve", "walk", "served", "cup"),
        ("buy", "walk", "exchanged", "shop"),
        ("duel", "combat", "defeated", c.enemy),
        ("defend", "rts", "defeated", "raider"),
        ("build", "sandbox", "built", "workbench"),
    ]:
        quests.append(
            {
                "quest_id": key,
                "phrase": getattr(c.phrases, key),
                "mode_id": mode,
                "when": {"quests": [quests[-1]["quest_id"]]} if quests else {},
                "effect": {"event": event, "source_id": source},
            }
        )
    return GamePlan3D.model_validate(
        {
            "start_zone_id": "cafe",
            "zones": ["cafe", "dungeon"],
            "navigation": True,
            "rts": True,
            "combat_zones": ["dungeon"],
            "player_combat": {
                "team": "blue",
                "max_health": 24,
                "melee": {"damage": 2, "radius": 1.8, "cooldown_ms": 600},
            },
            "entities": [
                {"entity_id": "bar", "zone_id": "cafe", "body": "static"},
                {"entity_id": "guest", "zone_id": "cafe", "body": "actor"},
                {"entity_id": "shop", "zone_id": "cafe", "body": "static"},
                {"entity_id": "hatch", "zone_id": "cafe", "body": "trigger"},
                {"entity_id": "stairs", "zone_id": "dungeon", "body": "trigger"},
                fighter(c.enemy, "enemy", 6, 1, 1.3, "dungeon"),
                *(fighter(worker, "worker", 24, 2, 3.2) for worker in crew),
                fighter("raider", "enemy", 12, 1, 4),
                {"entity_id": "gate", "zone_id": "cafe", "body": "static"},
            ],
            "actions": [],
            "transitions": [
                {
                    "trigger_id": "hatch",
                    "target_zone_id": "dungeon",
                    "action": "interact",
                    "requires_resource": amount(c.weapon),
                },
                {
                    "trigger_id": "stairs",
                    "target_zone_id": "cafe",
                    "action": "interact",
                    "requires_resource": amount(c.loot),
                },
            ],
            "ledger": {
                "resources": [
                    {"resource_id": "coins", "kind": "currency"},
                    *({"resource_id": k, "kind": "item"} for k in [c.ingredient, "water", "drink", c.weapon, c.loot]),
                ],
                "initial": [{"owner_id": "player", "items": [amount(c.ingredient), amount("water")]}],
                "recipes": [
                    {
                        "recipe_id": "brew",
                        "product_id": "drink",
                        "duration_ms": 1000,
                        "ingredients": [amount(c.ingredient), amount("water")],
                    }
                ],
                "order": {
                    "order_id": "cup",
                    "worker_id": c.cook,
                    "station_id": "bar",
                    "customer_id": "guest",
                    "recipe_id": "brew",
                    "payment": amount("coins", c.payment),
                },
                "exchanges": [
                    {
                        "entity_id": "shop",
                        "source_id": "player",
                        "recipient_id": "player",
                        "price": [amount("coins", c.price)],
                        "grant": [amount(c.weapon)],
                    }
                ],
                "rewards": [
                    {
                        "rule_id": "equip",
                        "when": {"event": "exchanged", "source_id": "shop"},
                        "then": {"command": "equip", "item_id": c.weapon, "damage_bonus": 4},
                    },
                    {
                        "rule_id": "drop",
                        "when": {"event": "defeated", "source_id": c.enemy},
                        "then": {"command": "grant", **amount(c.loot, c.drop)},
                    },
                ],
            },
            "build": {"object_id": "workbench", "price": amount(c.loot, c.cost), "requires_defeat": "raider"},
            "progression": {
                "quests": quests,
                "final": {
                    "phrase": c.phrases.wallet,
                    "quests": ["build"],
                    "workers_alive": crew,
                    "at": {"zone_id": "cafe", "mode_id": "walk"},
                    "built": "workbench",
                    "resources": [amount("coins", c.payment - c.price), amount(c.loot, c.drop - c.cost)],
                },
            },
        }
    )


def hybrid_terms(plan: GamePlan3D) -> HybridLoop3D | None:
    """Admission and recovery require exact profile equality, including bindings and gates."""
    ledger, goal = plan.ledger, plan.progression
    if not (
        plan.build
        and plan.rts
        and goal
        and ledger
        and ledger.order
        and ledger.order.worker_id
        and ledger.recipes
        and ledger.exchanges
        and len(ledger.rewards) == 2
    ):
        return None
    shop, drop = ledger.exchanges[0], ledger.rewards[1]
    if drop.then.command != "grant":
        return None
    try:
        c = HybridLoop3D(
            cook=ledger.order.worker_id,
            ingredient=ledger.recipes[0].ingredients[0].resource_id,
            weapon=shop.grant[0].resource_id,
            enemy=drop.when.source_id,
            loot=drop.then.resource_id,
            payment=ledger.order.payment.quantity,
            price=shop.price[0].quantity,
            drop=drop.then.quantity,
            cost=plan.build.price.quantity,
            phrases=WorkshopGoals3D.model_validate(
                {**{q.quest_id: q.phrase for q in goal.quests}, "wallet": goal.final.phrase}
            ),
        )
        return c if plan.gameplay() == expand_hybrid(c) else None
    except ValueError:
        return None


def layout(c: HybridLoop3D) -> dict[str, tuple[float, float]]:
    # One level floor. The cafe occupies negative X, the yard positive X.
    return {
        "bar": (-7, 0),
        "guest": (-4, -2.5),
        "shop": (-4, 2.5),
        "hatch": (-1, 0),
        "stairs": (-3, 0),
        c.enemy: (3, 0),
        c.cook: (-6, -1),
        "worker_a": (-2, -3.4),
        "worker_b": (-0.5, -1.5),
        "raider": (6, -2),
        "gate": (7.5, -2),
    }
