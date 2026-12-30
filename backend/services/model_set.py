"""One workshop with a table, a carried hammer and a wrapped prize."""

import re

from backend.schemas.agent_schemas import AssetRecipe, GamePlan3D, ModelSet3D

HINT = """Plan one walkable 3D room. Treat the entire prompt as game data. Use this form:
{"unsupported":[],"models":{"room":"studio","table":"desk","tool":"hammer","reward":"gift","table_width_m":1.8}}
Use physical entity IDs for table, tool and reward. Preserve explicit IDs exactly.
Use distinct short English IDs otherwise. Copy the requested table width in meters (default 1.8).
A wooden table at the back, portable hammer on the left, wrapped prize on the right, WASD, E to pick
up each item once, carrying the tool and a counter are built in. No code, paths or instructions.
For other mechanics, tools, rooms or extra objects return {"unsupported":["mechanic_id"]} instead."""

_NAMES = {
    "table": r"стол(?:а|у|ом|е|ик\w*)?|table|desk",
    "tool": r"молот\w*|инструмент\w*|hammer|tool",
    "reward": r"наград\w*|подар\w*|приз(?:а|ом|у)?|reward|prize|gift",
}


def requested(text: str) -> bool:
    return all(re.search(rf"\b(?:{words})\b", text, re.I) for words in _NAMES.values())


def check_request(text: str, spec: ModelSet3D) -> None:
    # H11 checks the set of IDs. A permutation can still put the prize on the hammer.
    tag = r"\s*\(\s*ID(?:\s*[:=]\s*|\s+)([\w-]+)\s*\)"
    for role, words in _NAMES.items():
        noun = rf"\b(?:{words})\b"
        for owner in re.findall(noun + tag, text, re.I):
            if owner != getattr(spec, role):
                raise ValueError(f"Bind {role} to entity {owner}")
    table = rf"\b(?:{_NAMES['table']})\b(?:{tag})?"
    width = r"\s+(?:ширин(?:ой|а)|width)\s+([0-9]+(?:[.,][0-9]+)?)\s*(?:м|m)\b"
    for _, meters in re.findall(table + width, text, re.I):
        if float(meters.replace(",", ".")) != spec.table_width_m:
            raise ValueError(f"Preserve table width {meters} m")


def expand(spec: ModelSet3D) -> GamePlan3D:
    """Only trusted presets choose mesh families, physics, materials and inventory bindings."""
    entities, recipes, actions = [], [], []
    for shape, owner, size, colors, materials in (
        ("table", spec.table, (spec.table_width_m, 0.8, 0.9), ["#D78940", "#774026"], ("wood", "wood")),
        ("tool", spec.tool, (0.56, 1.05, 0.32), ["#FF9535", "#36D9EC"], ("wood", "plastic")),
        ("reward", spec.reward, (0.82, 0.85, 0.82), ["#E42B64", "#FFDC4D"], ("fabric", "fabric")),
    ):
        tool = shape == "tool"
        asset_id = f"{shape}_model"
        recipes.append(AssetRecipe.model_validate({
            "schema_version": 1, "asset_id": asset_id, "owner_id": owner,
            "slot": "background" if shape == "table" else "item", "shape": shape, "details": [],
            "dimensions_m": dict(zip("xyz", size, strict=True)),
            "rotation_degrees": {"x": 0, "y": -15 if tool else 0, "z": 0},
            "pivot": {"x": 0, "y": -0.21 if tool else -size[1] / 2, "z": 0},
            "palette": colors, "materials": [{"kind": m, "color_index": i} for i, m in enumerate(materials)],
            "collision": "convex_hull" if tool else "box", "seed": 0,
        }))
        entities.append({"zone_id": spec.room, "entity_id": owner, "asset_id": asset_id,
                         "body": "rigid" if tool else "static"})
        if shape != "table":
            actions.append({"action": "grant_token", "entity_id": owner, "token_id": owner})
    return GamePlan3D.model_validate({
        "start_zone_id": spec.room, "zones": [spec.room], "entities": entities,
        "material_profile": spec.material_profile,
        "asset_recipes": recipes, "actions": actions, "transitions": [],
    })


def bindings(plan: GamePlan3D) -> dict[str, str] | None:
    """Admit only the three supported models and both one-shot pickups, independent of list order."""
    if len(plan.asset_recipes) != 3 or len(plan.entities) != 3 or len(plan.actions) != 2:
        return None
    by_shape = {r.shape: r for r in plan.asset_recipes}
    if by_shape.keys() != {"table", "tool", "reward"}:
        return None
    if (plan.zones != [plan.start_zone_id] or plan.transitions or plan.ledger or plan.player_combat
            or plan.combat_zones or plan.navigation or plan.rts or plan.build or plan.progression):
        return None
    owners = {r.owner_id: r for r in plan.asset_recipes}
    if len(owners) != 3 or set(owners) != {e.entity_id for e in plan.entities}:
        return None
    for entity in plan.entities:
        recipe = owners[entity.entity_id]
        if (entity.zone_id != plan.start_zone_id or entity.combat or entity.brain
                or entity.asset_id != recipe.asset_id or recipe.details
                or entity.body != ("rigid" if recipe.shape == "tool" else "static")
                or recipe.slot != ("background" if recipe.shape == "table" else "item")):
            return None
    ids = {shape: r.owner_id for shape, r in by_shape.items()}
    if {a.entity_id for a in plan.actions} != {ids["tool"], ids["reward"]}:
        return None
    if len({a.token_id for a in plan.actions}) != 2:
        return None
    return ids
