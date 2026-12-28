"""One physical chair recipe, bound independently across a 5 by 4 seating area."""

from backend.schemas.agent_schemas import GameIRV3, GamePlan3D
from backend.services.ir3_planner import assemble_game_ir_v3

PLAN = {
    "start_zone_id": "hall", "zones": ["hall"], "actions": [], "transitions": [],
    "entities": [{"entity_id": "chair00", "zone_id": "hall", "body": "static", "asset_id": "seat00"}],
    "asset_recipes": [{
        "schema_version": 1, "asset_id": "seat00", "owner_id": "chair00", "slot": "background",
        "shape": "chair", "details": [], "collision": "box", "seed": 32,
        "dimensions_m": {"x": 0.62, "y": 1.05, "z": 0.58},
        "rotation_degrees": {"x": 0, "y": 0, "z": 0}, "pivot": {"x": 0, "y": -0.525, "z": 0},
        "palette": ["#1C9FAD", "#A75724"],
        "materials": [{"kind": "fabric", "color_index": 0}, {"kind": "wood", "color_index": 1}],
    }],
}


def chairs(count=20) -> GameIRV3:
    # Feed the versioned builder directly. The prompt planner has only eight placement slots.
    world = assemble_game_ir_v3(GamePlan3D.model_validate(PLAN)).model_dump()
    world["spawn_transform"]["position"]["x"] = -4.25
    body = world["entities"].pop()
    recipe = world["asset_recipes"].pop()
    for i in range(count):
        owner, asset = f"chair{i:02}", f"seat{i:02}"
        world["asset_recipes"].append(dict(recipe, owner_id=owner, asset_id=asset))
        world["entities"].append(dict(
            body, entity_id=owner, components=dict(body["components"], asset_id=asset),
            transform={
                "position": {"x": (i % 5 - 2) * 1.55, "y": 0, "z": (i // 5 - 1.5) * 1.65},
                "rotation_degrees": {"x": 0, "y": 155 + (i % 5 - 2) * 8, "z": 0},
            },
        ))
    return GameIRV3.model_validate(world)
