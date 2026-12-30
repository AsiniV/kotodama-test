"""One closed v3 profile, expanded into ordinary H14–H18 components before admission."""

from backend.schemas.agent_schemas import CafeLoop3D, GamePlan3D


def expand_cafe(c: CafeLoop3D) -> GamePlan3D:
    def bundle(item, quantity=1):
        return [{"resource_id": item, "quantity": quantity}]

    def exchange(owner, price, product):
        return {
            "entity_id": owner,
            "source_id": "player",
            "recipient_id": "player",
            "price": price,
            "grant": bundle(product),
        }

    def reward(key, event, source, **command):
        return {"rule_id": key, "when": {"event": event, "source_id": source}, "then": command}

    items = [c.ingredient, c.drink, c.weapon, c.loot, c.recipe]
    # The second recipe is an instant, one-use H18 exchange. The loot is its only ingredient.
    return GamePlan3D.model_validate(
        {
            "start_zone_id": c.cafe,
            "zones": [c.cafe, c.dungeon],
            "navigation": True,
            "combat_zones": [c.dungeon],
            "player_combat": {
                "team": "blue",
                "max_health": 24,
                "melee": {"damage": 2, "radius": 1.8, "cooldown_ms": 600},
            },
            "entities": [
                {"entity_id": "bar", "zone_id": c.cafe, "body": "static"},
                {"entity_id": "hatch", "zone_id": c.cafe, "body": "trigger"},
                {"entity_id": "guest", "zone_id": c.cafe, "body": "actor"},
                {"entity_id": "shop", "zone_id": c.cafe, "body": "static"},
                {"entity_id": "menu", "zone_id": c.cafe, "body": "static"},
                {"entity_id": "stairs", "zone_id": c.dungeon, "body": "trigger"},
                {
                    "entity_id": c.enemy,
                    "zone_id": c.dungeon,
                    "body": "actor",
                    "brain": "enemy",
                    "combat": {
                        "team": "red",
                        "max_health": 6,
                        "melee": {"damage": 1, "radius": 1.3, "cooldown_ms": 1200},
                    },
                },
            ],
            "actions": [],
            "transitions": [
                {"trigger_id": "hatch", "target_zone_id": c.dungeon, "action": "interact"},
                {"trigger_id": "stairs", "target_zone_id": c.cafe, "action": "interact"},
            ],
            "ledger": {
                "resources": [
                    {"resource_id": "coins", "kind": "currency"},
                    *({"resource_id": key, "kind": "item"} for key in items),
                ],
                "initial": [{"owner_id": "player", "items": bundle(c.ingredient)}],
                "recipes": [
                    {
                        "recipe_id": "brew",
                        "product_id": c.drink,
                        "ingredients": bundle(c.ingredient),
                        "duration_ms": 1000,
                    },
                    {"recipe_id": c.recipe, "product_id": c.recipe, "ingredients": bundle(c.loot), "duration_ms": 1},
                ],
                "order": {
                    "order_id": "cup",
                    "recipe_id": "brew",
                    "station_id": "bar",
                    "customer_id": "guest",
                    "payment": {"resource_id": "coins", "quantity": c.payment},
                },
                "exchanges": [
                    exchange("shop", bundle("coins", c.price), c.weapon),
                    exchange("menu", bundle(c.loot), c.recipe),
                ],
                "rewards": [
                    reward("arm", "exchanged", "shop", command="equip", item_id=c.weapon, damage_bonus=4),
                    reward("drop", "defeated", c.enemy, command="grant", resource_id=c.loot, quantity=1),
                    reward("learn", "granted", c.loot, command="unlock", exchange_id="menu"),
                ],
            },
        }
    )


def cafe_terms(plan: GamePlan3D) -> CafeLoop3D | None:
    """Only admit the exact supported structure, including on job recovery."""
    ledger = plan.ledger
    if not ledger or not ledger.order or len(ledger.recipes) != 2 or len(ledger.exchanges) != 2:
        return None
    first, second = ledger.recipes
    shop, _ = ledger.exchanges
    if len(plan.combat_zones) != 1 or len(ledger.rewards) != 3:
        return None
    terms = CafeLoop3D(
        cafe=plan.start_zone_id,
        dungeon=plan.combat_zones[0],
        enemy=ledger.rewards[1].when.source_id,
        ingredient=first.ingredients[0].resource_id,
        drink=first.product_id,
        payment=ledger.order.payment.quantity,
        weapon=shop.grant[0].resource_id,
        price=shop.price[0].quantity,
        loot=second.ingredients[0].resource_id,
        recipe=second.recipe_id,
    )
    expected = expand_cafe(terms)
    expected.player_clips = plan.player_clips
    return terms if plan.gameplay() == expected else None
