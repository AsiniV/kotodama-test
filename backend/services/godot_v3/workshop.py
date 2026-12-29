"""Trusted upstairs workshop. H38 interact and the H13 ledger own both transactions."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from backend.schemas.agent_schemas import (
    Exchange3D,
    ModuleManifest3D,
    Recipe3D,
    Resource3D,
    ResourceAmount3D,
)
from backend.services.godot_v3 import module_api, module_manifest

HALL = "upper_hall"
VERSION = "1.0.0"


class WorkshopAddition(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, revalidate_instances="always")

    api_version: str
    module_id: Literal["workshop"]
    attach_to: Literal["upper_hall"]
    station: Literal["press"]


class RecipeAddition(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, revalidate_instances="always")

    api_version: str
    module_id: Literal["recipe"]
    attach_to: Literal["workshop"]
    station: Literal["press"]
    ingredient: Literal["blank"]
    product: Literal["pendant"]


def module(name: str) -> module_manifest.Module:
    if name == "workshop":
        parent = "floor"
        objects = [
            {"entity_id": key, "zone_id": HALL, "body": "static", "position": {"x": x, "y": 0, "z": z}}
            for key, x, z in [("supply", 3.2, 0), ("press", 0, -1.8)]
        ]
        terms = {"blank_cost": 1}
    elif name == "recipe":
        parent, objects, terms = "workshop", [], {"pendant_blanks": 1}
    else:
        raise ValueError("Unknown workshop module")
    manifest = ModuleManifest3D(
        module_id=name,
        version=VERSION,
        api_version=module_api.API.api_version,
        requires={parent: VERSION},
        entry_points=[],
        exit_points=[],
        objects=objects,
        local_state=terms,
        resources=[],
    )
    return module_manifest.Module(manifest, {module_manifest.MANIFEST: manifest.model_dump_json().encode()}, [])


def bindings(
    player: str, modules: list[module_manifest.Module],
) -> tuple[list[Resource3D], list[Recipe3D], list[Exchange3D]]:
    """Give the same validated terms to GameIR and the runtime registry."""
    shop = modules[1]
    blank = shop.qualify("blank")
    resources = [Resource3D(resource_id=blank, kind="item")]
    recipes = []
    exchanges = [
        Exchange3D(
            entity_id=shop.qualify("supply"),
            source_id=player,
            recipient_id=player,
            price=[ResourceAmount3D(resource_id="coins", quantity=shop.manifest.local_state["blank_cost"])],
            grant=[ResourceAmount3D(resource_id=blank, quantity=1)],
        )
    ]
    if len(modules) == 3:
        recipe = modules[2]
        product = recipe.qualify("pendant")
        resources.append(Resource3D(resource_id=product, kind="item"))
        # An interaction makes a single batch immediately, like an H18 upgrade.
        batch = Recipe3D(
            recipe_id=recipe.qualify("stamp"),
            product_id=product,
            duration_ms=1,
            ingredients=[ResourceAmount3D(resource_id=blank, quantity=recipe.manifest.local_state["pendant_blanks"])],
        )
        recipes.append(batch)
        exchanges.append(
            Exchange3D(
                entity_id=shop.qualify("press"),
                source_id=player,
                recipient_id=player,
                price=batch.ingredients,
                grant=[ResourceAmount3D(resource_id=batch.product_id, quantity=1)],
            )
        )
    return resources, recipes, exchanges
