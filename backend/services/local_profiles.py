"""Small single-purpose v3 plans. Only trusted code chooses owners, geometry and controls."""

import re
from typing import Annotated, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from backend.schemas.agent_schemas import GamePlan3D, WorldId

Amount = Annotated[int, Field(gt=0, le=2_147_483_647)]


class Terms(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    room: WorldId


class Passage(Terms):
    workers: list[WorldId] = Field(min_length=3, max_length=3)
    attendant: WorldId


class Workshop(Terms):
    yard: WorldId
    balance: Amount
    cost: Amount


class Drink(Terms):
    ingredient: WorldId
    drink: WorldId
    seconds: int = Field(ge=1, le=120)
    payment: Amount


class Restock(Drink):
    refill_price: Amount
    second_payment: Amount


class Kitchen(Drink):
    balance: Amount
    cost: Amount


class Visit(Drink):
    dungeon: WorldId
    material: WorldId
    cost: Amount


T = TypeVar("T", bound=Terms)


class Reply(BaseModel, Generic[T]):
    model_config = ConfigDict(strict=True, extra="forbid")
    unsupported: list[WorldId] = Field(max_length=32)
    terms: T | None = None


def request(text: str, *, construction: bool, selection: bool):
    """Select a vocabulary by requested mechanics. The model still supplies the game data."""
    text = text.casefold()
    if selection and not construction and re.search(r"перегород|partition|narrow passage", text):
        return Reply[Passage], (
            "One RTS room. Give the three mobile workers' IDs in order, and the separate counter attendant. "
            "The built-in partition has a narrow gap at local (-1.8, 2). No room transition."
        )
    if (
        construction
        and re.search(r"выход|exit", text)
        and re.search(r"справа|правый|right", text)
        and re.search(r"снес|снос|demolish|delete", text)
        and not re.search(r"работник|рабочи|worker|перенос|relocat", text)
    ):
        return Reply[Workshop], (
            "Grid workshop with a protected exit on the right to a yard and a return door. "
            "Give the room ID, yard ID, starting coin balance and one workbench cost. Demolition refunds once."
        )
    if not re.search(r"кафе|café|cafe", text):
        return None
    drink = (
        "One cafe counter, one guest station. Give room ID, ingredient and drink IDs, cooking seconds "
        "and payment in coins (use 1 if unspecified). Translate leaves as leaves and coffee beans as beans. "
    )
    if not construction and re.search(r"(?:два|2) заказа|втор\w* заказ|two orders", text):
        return Reply[Restock], drink + (
            "Two consecutive orders for the same drink. One portion initially. Give the first payment, "
            "price to refill one ingredient portion, and payment for the second order."
        )
    if construction and re.search(r"подземел|dungeon", text) and re.search(r"заперт|locked", text):
        return Reply[Visit], drink + (
            "Build a workbench to unlock the dungeon hatch. Cook only after returning. Give dungeon ID, "
            "building material ID (boards are wood) and quantity spent as cost. Initial stock covers one build."
        )
    if construction and re.search(r"сохран|save|reopen", text) and re.search(r"вари|готовит|cook|brew", text):
        return Reply[Kitchen], drink + (
            "Grid workbench and saved cooking timer. Give starting coin balance BEFORE spending and the bench cost."
        )
    return None


HINT = """Extract only the supported game terms from the user data. Return {"unsupported":[],"terms":{...}}.
Use short English IDs (cafe for кафе) unless explicitly supplied, then preserve them exactly.
Never output scripts, geometry or actions. For any unsupported mechanic return {"unsupported":["mechanic_id"]}.
"""


def _amount(key, quantity=1):
    return {"resource_id": key, "quantity": quantity}


def expand(terms: Terms) -> GamePlan3D:
    home = terms.room
    entities, zones, doors = [], [home], []
    plan = {"start_zone_id": home, "zones": zones, "entities": entities, "transitions": doors, "actions": []}

    def entity(key, body="static", zone=home, **extra):
        entities.append(dict(entity_id=key, zone_id=zone, body=body, **extra))

    def connect(away, outward, back):
        zones.append(away)
        for key, source, target in ((outward, home, away), (back, away, home)):
            entity(key, "trigger", source)
            doors.append({"trigger_id": key, "target_zone_id": target, "action": "interact"})

    if isinstance(terms, Passage):
        team = {"team": "blue", "max_health": 12}
        plan.update(navigation=True, rts=True, player_combat=team)
        for worker in terms.workers:
            entity(worker, "actor", brain="worker", combat=team)
        entity(terms.attendant, "actor")
        for key in ("counter", "north", "south"):
            entity(key)
        return GamePlan3D.model_validate(plan)

    stock = []
    resources = [{"resource_id": "coins", "kind": "currency"}]
    ledger = {"resources": resources, "initial": [{"owner_id": "player", "items": stock}]}
    plan["ledger"] = ledger
    if isinstance(terms, Workshop | Kitchen | Visit):
        currency = terms.material if isinstance(terms, Visit) else "coins"
        if currency != "coins":
            resources.append({"resource_id": currency, "kind": "currency"})
        funds = terms.cost if isinstance(terms, Visit) else terms.balance
        if funds < terms.cost:
            raise ValueError("The opening balance must cover one workbench")
        stock.append(_amount(currency, funds))
        plan["build"] = {"object_id": "workbench", "price": _amount(currency, terms.cost)}
    if isinstance(terms, Workshop):
        connect(terms.yard, "door", "return_gate")
        plan["counter_side"] = "right"
    if isinstance(terms, Drink):
        entity("bar")
        entity("guest", "actor")
        stock.append(_amount(terms.ingredient))
        resources.extend({"resource_id": key, "kind": "item"} for key in (terms.ingredient, terms.drink))
        order = {
            "order_id": "cup",
            "station_id": "bar",
            "customer_id": "guest",
            "recipe_id": "brew",
            "payment": _amount("coins", terms.payment),
        }
        ledger.update(
            order=order,
            recipes=[
                {
                    "recipe_id": "brew",
                    "ingredients": [_amount(terms.ingredient)],
                    "product_id": terms.drink,
                    "duration_ms": terms.seconds * 1000,
                }
            ],
        )
        if isinstance(terms, Restock):
            if terms.refill_price > terms.payment or terms.seconds != 1:
                raise ValueError("Two-order service needs an affordable refill and one-second brew")
            entity("shop")
            order.update(order_id="first", follow_up={"order_id": "second", "payment": terms.second_payment})
            ledger["exchanges"] = [
                {
                    "entity_id": "shop",
                    "source_id": "player",
                    "recipient_id": "player",
                    "price": [_amount("coins", terms.refill_price)],
                    "grant": [_amount(terms.ingredient)],
                }
            ]
        if isinstance(terms, Visit):
            if terms.seconds != 1 or terms.material == "coins":
                raise ValueError("Gated service needs a separate building material and a one-second brew")
            connect(terms.dungeon, "hatch", "stairs")
            order["after_visit"] = terms.dungeon
            plan.update(
                combat_zones=[terms.dungeon],
                player_combat={
                    "team": "blue",
                    "max_health": 24,
                    "melee": {"damage": 2, "radius": 1.8, "cooldown_ms": 600},
                },
            )
    return GamePlan3D.model_validate(plan)


def identify(plan: GamePlan3D) -> Terms | None:
    """Recover terms for worker routing only if the entire saved plan matches the expansion."""
    ledger = plan.ledger
    if plan.rts and not ledger and len(plan.entities) == 7:
        terms = Passage(
            room=plan.start_zone_id,
            workers=[e.entity_id for e in plan.entities[:3]],
            attendant=plan.entities[3].entity_id,
        )
    elif ledger and (order := ledger.order) and len(ledger.recipes) == 1 and ledger.initial:
        recipe = ledger.recipes[0]
        if recipe.duration_ms % 1000 or recipe.duration_ms > 120000:
            return None
        drink = {
            "room": plan.start_zone_id,
            "ingredient": recipe.ingredients[0].resource_id,
            "drink": recipe.product_id,
            "seconds": recipe.duration_ms // 1000,
            "payment": order.payment.quantity,
        }
        if order.follow_up and ledger.exchanges:
            terms = Restock(
                **drink, refill_price=ledger.exchanges[0].price[0].quantity, second_payment=order.follow_up.payment
            )
        elif plan.build and order.after_visit:
            terms = Visit(
                **drink,
                dungeon=order.after_visit,
                material=plan.build.price.resource_id,
                cost=plan.build.price.quantity,
            )
        elif plan.build and not plan.rts and not plan.progression:
            terms = Kitchen(**drink, balance=ledger.initial[0].items[0].quantity, cost=plan.build.price.quantity)
        else:
            return None
    else:
        return None
    try:
        return terms if expand(terms) == plan.gameplay() else None
    except ValueError:
        return None


def layout(terms):
    if isinstance(terms, Passage):
        return {
            **{key: (-5.5, -1 + i * 1.3) for i, key in enumerate(terms.workers)},
            terms.attendant: (-3.4, -3),
            "counter": (-3.4, -4),
            "north": (-1.8, -1.85),
            "south": (-1.8, 3.85),
        }
    if isinstance(terms, Drink):
        return {"bar": (-3, 0), "guest": (0, -2.5), "shop": (0, 2.5), "hatch": (3, 0), "stairs": (-3, 0)}
    return {}
