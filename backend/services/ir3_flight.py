"""One bounded v3 movement profile. Pads are local mode triggers, never navigation goals."""

from backend.schemas.agent_schemas import (
    Entity3D,
    EntityComponents3D,
    Flight3D,
    GameIRV3,
    GamePlan3D,
    LocalTransform3D,
    Mode3D,
    ModeGraph3D,
    ModeState3D,
    RequiredGoal3D,
    Room3D,
    Transition3D,
    Vector3,
    Zone3D,
)


def _at(x: float, y: float) -> LocalTransform3D:
    return LocalTransform3D(position=Vector3(x=x, y=y, z=0))


def _pads(zone: str, profile: Flight3D) -> list[Entity3D]:
    return [
        Entity3D(
            entity_id=key, zone_id=zone, transform=point,
            components=EntityComponents3D(body="trigger", visible=False),
        )
        for key, point in ((profile.launch_id, _at(-4, 0)), (profile.landing_id, _at(4, 1)))
    ]


def expand(plan: GamePlan3D) -> GameIRV3:
    zone, profile = plan.start_zone_id, plan.flight
    assert profile is not None
    if (plan.zones != [zone] or plan.entities or plan.actions or plan.transitions or plan.asset_recipes
            or plan.navigation or plan.build or plan.rts or plan.ledger or plan.player_combat
            or plan.combat_zones or plan.progression):
        raise ValueError("Flight needs one zone, empty entities/actions/transitions and no other mechanics")
    pads = _pads(zone, profile)
    walk = ModeState3D(zone_id=zone, mode_id="walk")
    air = ModeState3D(zone_id=zone, mode_id="flight")
    modes, edges = [], []
    for source, target, action in ((walk, air, "takeoff"), (air, walk, "land")):
        modes.append(Mode3D(mode_id=source.mode_id, controls="character", camera="overhead",
                            ui="hud", allowed_actions=["move", action]))
        for pad in pads:
            edges.append(Transition3D(trigger_id=pad.entity_id, source=source, target=target, action=action))
    return GameIRV3(
        schema_version=3, flight=profile, material_profile=plan.material_profile,
        start_zone_id=zone, spawn_transform=pads[0].transform,
        zones=[Zone3D(zone_id=zone, transform=_at(0, 0), room=Room3D(width=14, depth=10, height=6))],
        entities=pads,
        mode_graph=ModeGraph3D(
            start_mode_id="walk", modes=modes, transitions=edges,
            required_goals=[RequiredGoal3D(zone_id=zone, mode_id="flight")],
        ),
    )


def check(ir: GameIRV3) -> None:
    """Raw IR also enters the builder. Keep the solid pads and mode graph in the same frame."""
    profile, graph = ir.flight, ir.mode_graph
    assert profile is not None
    zone = ir.zones[0]
    if (len(ir.zones) != 1 or ir.navigation or ir.build or ir.asset_recipes or ir.player_combat
            or ir.ledger or ir.progression or zone.transform != _at(0, 0)
            or zone.room != Room3D(width=14, depth=10, height=6)):
        raise ValueError("flight requires one 14 x 10 x 6 m room at the origin without ground navigation")
    pads = _pads(zone.zone_id, profile)
    ids = {pad.entity_id for pad in pads}
    if len(ids) != 2 or ids & {"player", zone.zone_id} or ir.spawn_transform != pads[0].transform:
        raise ValueError("flight requires distinct pad IDs and a spawn on the launch pad")
    if len(ir.entities) != 2 or any(pad not in ir.entities for pad in pads):
        raise ValueError("flight requires the two island triggers at their platform heights")
    if graph is None or graph.start_mode_id != "walk" or {m.mode_id for m in graph.modes} != {"walk", "flight"}:
        raise ValueError("flight requires walk and flight modes starting on foot")
    for mode in graph.modes:
        action = "takeoff" if mode.mode_id == "walk" else "land"
        if (mode.controls, mode.camera, mode.ui, set(mode.allowed_actions)) != (
            "character", "overhead", "hud", {"move", action}
        ):
            raise ValueError(f"flight needs character movement and {action} in {mode.mode_id}")
    if len(graph.transitions) != 4 or any(
        edge.trigger_id not in ids or edge.entry_point_id or edge.source == edge.target
        or edge.action != ("takeoff" if edge.source.mode_id == "walk" else "land")
        for edge in graph.transitions
    ):
        raise ValueError("each flight pad needs a local takeoff and landing route")
