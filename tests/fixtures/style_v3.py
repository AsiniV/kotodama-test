"""Metric comparison rooms. Reuse H31 recipes and H21 controls."""

import math

from backend.schemas.agent_schemas import GameIRV3, ModelSet3D
from backend.services import model_set


def rooms() -> GameIRV3:
    def at(x=0, z=0):
        return {"position": {"x": x, "y": 0, "z": z}}

    entities, recipes, edges = [], [], []
    for zone, mode, other, target in (("cafe", "walk", "dungeon", "combat"), ("dungeon", "combat", "cafe", "walk")):
        direct = {"zone_id": zone, "mode_id": mode}
        top = {"zone_id": zone, "mode_id": "rts"}
        switch, door = f"map_{zone}", f"exit_{zone}"
        edges.extend(
            [
                {"trigger_id": switch, "source": direct, "target": top, "action": "interact"},
                {"trigger_id": switch, "source": top, "target": direct, "action": "interact"},
                {
                    "trigger_id": door,
                    "source": direct,
                    "target": {"zone_id": other, "mode_id": target},
                    "entry_point_id": f"entry_{other}",
                    "action": "interact",
                },
            ]
        )
        for name, pos, components in [
            (switch, at(), {"body": "trigger"}),
            (door, at(2.4, -1), {"body": "trigger"}),
            (f"entry_{zone}", at(), {}),
            (f"ally_{zone}", at(-2, -2), {"body": "actor", "combat": {"team": "blue", "max_health": 8}}),
        ]:
            entities.append({"zone_id": zone, "entity_id": name, "transform": pos, "components": components})
        kit = model_set.expand(ModelSet3D(room=zone, table=f"desk_{zone}", tool="hammer", reward=f"gift_{zone}"))
        for recipe in kit.asset_recipes:
            if recipe.shape == "tool":
                continue
            asset = recipe.asset_id if zone == "cafe" else f"{recipe.asset_id}_other"
            components = {"body": "static", "asset_id": asset}
            if recipe.shape == "reward":
                components["interactable"] = {"action": "grant_token", "token_id": f"prize_{zone}"}
            recipes.append(dict(recipe.model_dump(), asset_id=asset))
            # Swap sides to distinguish the two rooms even with the same neutral RTS light.
            left = (recipe.shape == "table") == (zone == "cafe")
            entities.append(
                {
                    "zone_id": zone,
                    "entity_id": recipe.owner_id,
                    "components": components,
                    "transform": at(-1.65 if left else 1.65, 1),
                }
            )
    return GameIRV3.model_validate(
        {
            "schema_version": 3,
            "start_zone_id": "cafe",
            "spawn_transform": at(),
            "zones": [{"zone_id": z, "transform": at()} for z in ("cafe", "dungeon")],
            "player_combat": {
                "team": "blue",
                "max_health": 12,
                "melee": {"radius": 1.5, "damage": 2, "cooldown_ms": 600},
            },
            "entities": entities,
            "asset_recipes": recipes,
            "mode_graph": {
                "start_mode_id": "walk",
                "transitions": edges,
                "modes": [
                    {
                        "mode_id": m,
                        "controls": "character",
                        "camera": "overhead",
                        "ui": "hud",
                        "allowed_actions": actions,
                    }
                    for m, actions in (("walk", ["move", "interact"]), ("combat", ["move", "interact", "attack"]))
                ]
                + [
                    {
                        "mode_id": "rts",
                        "controls": "pointer",
                        "camera": "rts",
                        "ui": "map",
                        "allowed_actions": ["select", "interact"],
                    }
                ],
            },
        }
    )


def material_rooms(profile="ink") -> GameIRV3:
    """H53. Same box, positions, camera and two lights. GLBs first, then shared primitive meshes."""
    data = rooms().model_dump()
    data["entities"] = [e for e in data["entities"] if not e["components"]["asset_id"]]
    # Move the switch, entry and player together, keeping the health label off the test patches.
    data["spawn_transform"]["position"]["z"] = 2.45
    for entity in data["entities"]:
        if entity["components"]["body"] != "actor":
            entity["transform"]["position"]["z"] += 2.45
    data["asset_recipes"] = []
    data["material_profile"] = profile
    for zone in ("cafe", "dungeon"):
        for x, kind in zip((-2.35, 0, 2.35), ("wood", "metal", "stone"), strict=True):
            owner = f"{zone}_{kind}"
            transform = {"position": {"x": x, "y": 0, "z": 0}}
            components = {"body": "static"}
            size = {"x": 1.65, "y": 1.5, "z": 1.65}
            if zone == "cafe":
                components["asset_id"] = owner
                data["asset_recipes"].append({
                    "schema_version": 1, "asset_id": owner, "owner_id": owner, "slot": "background",
                    "shape": "box", "details": [], "dimensions_m": size, "collision": "box", "seed": 71,
                    "pivot": {"x": 0, "y": -0.75, "z": 0}, "rotation_degrees": {"x": 0, "y": 0, "z": 0},
                    "palette": ["#8099BD"], "materials": [{"kind": kind, "color_index": 0}],
                })
            else:
                transform["scale"] = size
            data["entities"].append({
                "zone_id": zone, "entity_id": owner, "transform": transform, "components": components,
            })
    return GameIRV3.model_validate(data)


def natural(**options):
    return {
        "name": "natural",
        "props": {f"dungeon_{kind}": kind for kind in ("wood", "metal", "stone")},
        **options,
    }


def rock_room(quality="triplanar", density=1) -> GameIRV3:
    """Nine copies. Top face centres differ by whole tiles on each of three slopes."""
    data = rooms().model_dump()
    data["zones"] = [dict(data["zones"][0], room={"width": 14, "depth": 11, "height": 3})]
    data["asset_recipes"] = []
    data["player_combat"]["melee"] = None
    graph = data["mode_graph"]
    graph["modes"] = [m for m in graph["modes"] if m["mode_id"] != "combat"]
    graph["transitions"] = [e for e in graph["transitions"] if e["trigger_id"] == "map_cafe"]
    entities = data["entities"] = [e for e in data["entities"] if e["entity_id"] in ("map_cafe", "ally_cafe")]
    data["spawn_transform"]["position"]["x"] = 6
    for entity in entities:
        entity["transform"]["position"]["x"] = 6
    bindings = {}
    for i, (x, size, yaw) in enumerate(((-4, 1.4, 0), (0, 2.0, 25), (4, 2.4, -17))):
        for z, pitch, roll in ((-3, 35, 0), (0, 0, 0), (3, 0, -50)):
            key = f"rock_{i}_{z}"
            bindings[key] = {"kind": "rock", "quality": quality}
            height, depth = (0.65 * size, 0.9 * size) if z else (size, size)
            # Tilt about the top centre, keeping it at (x, 1, z) on both sloped rows.
            position = {
                "x": x + height * math.sin(math.radians(roll)),
                "y": 1 - height * math.cos(math.radians(pitch or roll)) if z else 0,
                "z": z - height * math.sin(math.radians(pitch)),
            }
            transform = {
                "position": position, "scale": {"x": size, "y": height, "z": depth},
                "rotation_degrees": {"x": pitch, "y": 0 if z else yaw, "z": roll},
            }
            entities.append({
                "zone_id": "cafe", "entity_id": key, "transform": transform, "components": {"body": "static"},
            })
    data["material_profile"] = natural(props=bindings)
    ir = GameIRV3.model_validate(data)
    ir.material_profile.stone.scale = density
    return ir
