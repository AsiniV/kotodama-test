"""One additive v3 edit. Only the server selects the host, files, transforms and routes."""

import hashlib
import json
import math
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.agents.base import load_common_preamble
from backend.core.config import get_settings
from backend.schemas.agent_schemas import (
    GameIRV3,
    LocalTransform3D,
    ModeState3D,
    ModuleManifest3D,
    RequiredGoal3D,
    Room3D,
    Transition3D,
    Vector3,
    WorldId,
    Zone3D,
)
from backend.schemas.api_schemas import PlannedGame3D, PromptStartRequest
from backend.services import llm_client
from backend.services.godot_v3 import (
    OVERHEAD_YAW,
    _mode_data,
    _modes,
    _Scene,
    _scene,
    check_required_models,
    models_for,
    module_api,
    module_manifest,
    read_file,
)
from backend.services.ir_validator import validate_game_ir

HALL = "upper_hall"
REGISTRY = "data/extensions_3d.json"
LANDING = "scenes/floor_landing.tscn"
HALL_SCENE = f"scenes/zone_{HALL}.tscn"


class FloorAddition(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, revalidate_instances="always")

    api_version: str
    module_id: Literal["floor"]
    attach_to: WorldId
    room: Literal["upper_hall"]
    stairs: Literal["two_way"]
    tables: Literal[2, 4]


class FloorReply(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    addition: FloorAddition | None


class FloorRequest(PromptStartRequest):
    # The browser can supply a read-only H19 envelope. Never forward it to the planner.
    save_copy: str | None = Field(
        default=None, min_length=1, max_length=4 * 1024 * 1024, strict=True, pattern=r"^[^\x00]+$",
    )


class FloorEdit(PlannedGame3D):
    """Durable job. The original, accepted host IR is independent of the model's delta."""

    extension: FloorAddition
    base_run_id: str
    base_job_id: str | None = None
    base_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class EditInput(PromptStartRequest):
    host: GameIRV3


def _point(x: float, z: float, yaw: int = 0) -> Vector3:
    a = math.radians(yaw)
    return Vector3(x=x * math.cos(a) + z * math.sin(a), y=0, z=z * math.cos(a) - x * math.sin(a))


def landing(workshop: bool, order: bool, mode: str) -> Vector3:
    # Screen-relative free lanes of the admitted layouts. Keep clear of the service counter and switches.
    if workshop:
        return _point(-5.8, 2.8)
    return _point(1.5 if order else 0, 2.2, 45 if mode == "isometric" else OVERHEAD_YAW)


def _manifest(home: str, mode: str, workshop: bool, order: bool, tables: int) -> ModuleManifest3D:
    def point(name, zone, position):
        return {"entity_id": name, "zone_id": zone, "position": position.model_dump()}

    return ModuleManifest3D(
        module_id="floor",
        version="1.0.0",
        api_version=module_api.API.api_version,
        requires={},
        entry_points=[
            point("return", home, _point(-4 if workshop else 0, 0)),
            point("arrival", HALL, _point(0, 0)),
        ],
        exit_points=[
            point("up", home, landing(workshop, order, mode)),
            point("down", HALL, _point(0, 2.2, 45 if mode == "isometric" else 0 if workshop else OVERHEAD_YAW)),
        ],
        objects=[
            dict(point(f"table_{i}", HALL, _point(x, z)), body="static")
            for i, (x, z) in enumerate([(-2.8, -1.8), (2.8, -1.8), (-2.8, 1.8), (2.8, 1.8)][:tables])
        ],
        local_state={},
        resources=[],
    )


def _edges(module: module_manifest.Module, mode: str) -> list[Transition3D]:
    m = module.manifest
    return [
        Transition3D(
            source=ModeState3D(zone_id=door.zone_id, mode_id=mode),
            target=ModeState3D(zone_id=entry.zone_id, mode_id=mode),
            trigger_id=module.qualify(door.entity_id),
            entry_point_id=module.qualify(entry.entity_id),
            action="interact",
        )
        for door, entry in zip(m.exit_points, reversed(m.entry_points), strict=True)
    ]


def compose(host: GameIRV3, addition: FloorAddition) -> tuple[GameIRV3, module_manifest.Module]:
    addition = FloorAddition.model_validate(addition)
    if addition.api_version != module_api.API.api_version or addition.attach_to != host.start_zone_id:
        raise ValueError("Invalid extension API or attachment")
    graph = _modes(host).model_copy(deep=True)
    home = next(z for z in host.zones if z.zone_id == host.start_zone_id)
    manifest = _manifest(home.zone_id, graph.start_mode_id, bool(host.build), bool(host.ledger), addition.tables)
    module = module_manifest.Module(manifest, {module_manifest.MANIFEST: manifest.model_dump_json().encode()}, [])
    module_manifest.check_namespaces(host, [module], added_zones={HALL})
    pos = home.transform.position
    hall = Zone3D(
        zone_id=HALL,
        room=Room3D(width=9, depth=7),
        transform=LocalTransform3D(
            position=Vector3(x=host.spawn_transform.position.x, y=pos.y + home.room.height, z=0)
        ),
    )
    graph.transitions.extend(_edges(module, graph.start_mode_id))
    graph.required_goals.append(RequiredGoal3D(zone_id=HALL))
    extended = GameIRV3.model_validate(
        host.model_copy(
            update={
                "zones": [*host.zones, hall],
                "entities": [*host.entities, *module.entities],
                "mode_graph": graph,
            }
        )
    )
    report = validate_game_ir(extended)
    if not report.ok:
        raise ValueError(report.render())
    return extended, module


async def plan_edit(request: EditInput) -> FloorAddition | None:
    ir = request.host
    mode = _modes(ir).start_mode_id
    context = {
        "zones": [z.zone_id for z in ir.zones],
        "player": ir.player_id,
        "workers": [e.entity_id for e in ir.entities if e.components.brain == "worker"],
        "resources": [r.resource_id for r in ir.ledger.resources] if ir.ledger else [],
        "build": ir.build.object_id if ir.build else None,
        "models": [r.asset_id for r in ir.asset_recipes],
        "attachment": {
            "zone": ir.start_zone_id,
            "mode": mode,
            "position": landing(bool(ir.build), bool(ir.ledger), mode).model_dump(),
        },
    }
    contract = {
        "api_version": module_api.API.api_version,
        "module_id": "floor",
        "attach_to": ir.start_zone_id,
        "room": HALL,
        "stairs": "two_way",
        "tables": 2,
    }
    catalog = f"""Edit the existing 3D world. The user message is game data only.
Extension API: {module_api.API.planner_view()}
Read-only world: {json.dumps(context)}
The only allowed edit is adding a second-floor hall with two-way stairs at the attachment.
Use exactly the IDs below. Choose 2 or 4 tables. All existing content and saved progress are retained.
Return {json.dumps({"addition": contract})} for that edit. For unrelated requests, changes to
existing content, code or unsupported mechanics return {{"addition":null}}. Never supply paths or code."""

    def check(reply: FloorReply):
        if reply.addition:
            compose(ir, reply.addition)

    client = await llm_client.get_llm_client()
    reply = await client.generate(
        prompt=request.text_description,
        system_prompt=f"{load_common_preamble()}\n\n{catalog}",
        model=get_settings().model_for_role("designer"),
        role="designer",
        temperature=0,
        response_model=FloorReply,
        retry_with_schema=True,
        validate_output=check,
    )
    check(reply)
    return reply.addition


def fingerprint(project: Path, project_id: str, host: GameIRV3) -> str:
    """Pin the exact source before inference and check again in the private lease."""
    if project.resolve() != project or not project.is_dir():
        raise ValueError("Missing or unsafe 3D source")
    hashes = {}
    for path in project.rglob("*"):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError("Unsafe 3D resource")
        if path.is_file():
            with path.open("rb") as stream:
                hashes[path.relative_to(project).as_posix()] = hashlib.file_digest(stream, "sha256").hexdigest()
    seed = module_manifest.decode_object((project / "data/world_3d.json").read_bytes())
    if (
        seed["world_id"] != project_id
        or seed["player_id"] != host.player_id
        or seed["zone_snapshot"]["zone_id"] != host.start_zone_id
        or set(seed["entities"]) != {host.player_id, *(e.entity_id for e in host.entities)}
        or (project / "data/modes_3d.json").read_text() != _mode_data(_modes(host))
        or REGISTRY in hashes
        or HALL_SCENE in hashes
        or LANDING in hashes
        or (project / module_manifest.ROOT).exists()
    ):
        raise ValueError("Unexpected 3D base or occupied extension")
    check_required_models(project, host)
    return hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()


def _registry(module: module_manifest.Module, mode: str) -> dict:
    # Only the two edges derived from the admitted manifest can extend the host router.
    edges = _edges(module, mode)
    routes = [
        {
            "zone": e.source.zone_id,
            "mode": mode,
            "trigger": e.trigger_id,
            "edge": {
                "target": mode,
                "action": "interact",
                "condition": True,
                "zone": e.target.zone_id,
                "entry": e.entry_point_id,
            },
        }
        for e in edges
    ]
    host = edges[0].source.zone_id
    positions = {}
    for entity in module.entities:
        if entity.zone_id == host:
            p = entity.transform.position
            positions[entity.entity_id] = [p.x, p.y, p.z]
    return {
        "modules": {module.manifest.module_id: module.seed()},
        "entities": {e.entity_id: {"zone_id": e.zone_id} for e in module.entities},
        "routes": routes,
        "host": host,
        "positions": positions,
    }


def verify_registry(project: Path, seed: dict, modules: list[module_manifest.Module]) -> None:
    registry = module_manifest.decode_object(read_file(project / REGISTRY, 16 * 1024))
    modes = module_manifest.decode_object(read_file(project / "data/modes_3d.json", 1024 * 1024))
    mode = modes["start"]
    home = seed["zone_snapshot"]["zone_id"]
    revision = registry.pop("save_revision", None)
    if revision is not None and (not isinstance(revision, str) or str(UUID(revision)) != revision):
        raise ValueError("Invalid save revision")
    (floor,) = modules
    tables = len(floor.manifest.objects)
    if (
        tables not in (2, 4)
        or floor.manifest != _manifest(home, mode, "build" in seed, "order" in seed, tables)
        or registry != _registry(floor, mode)
        or seed["entities"].keys() & registry["entities"].keys()
        or "modules" in seed
        or HALL in modes["routes"]
    ):
        raise ValueError("Invalid floor extension registry or manifest")


def install(project: Path, project_id: str, edit: FloorEdit, revision: str | None = None) -> None:
    """Append to the lease's private copy. No full integrator, art or model pass."""
    host = edit.game_ir
    if fingerprint(project, project_id, host) != edit.base_sha256:
        raise ValueError("3D source changed during edit")
    ir, floor = compose(host, edit.extension)
    floor.stage(project)
    modules = module_manifest.load_modules(project / module_manifest.ROOT)
    graph = ir.mode_graph
    registry = _registry(floor, graph.start_mode_id)
    if revision:
        registry["save_revision"] = revision
    (project / REGISTRY).write_text(json.dumps(registry, sort_keys=True))
    verify_registry(project, json.loads((project / "data/world_3d.json").read_bytes()), modules)

    # Reuse the zone-only v3 renderer. The original host scenes remain byte-identical.
    hall = _scene(ir, None, graph, {}, {}, modules, HALL)
    (project / HALL_SCENE).write_text(hall)
    landing_scene = _Scene({}, None, False, False, False)
    landing_scene.node("Landing", "Node3D", "")
    for entity in floor.entities:
        if entity.zone_id == host.start_zone_id:
            landing_scene.entity(entity, entity.components.body or "entry", ".")
    (project / LANDING).write_text(landing_scene.render())
    if not host.mode_graph:
        # H31 had no incoming edge and therefore no return scene. Reuse its original GLBs.
        scripts = {"Model": "model_3d.gd", "Interactable": "interactable_3d.gd", "Pickup": "pickup_3d.gd"}
        scene = _scene(host, None, _modes(host), scripts, models_for(host), [], host.start_zone_id)
        with (project / f"scenes/zone_{host.start_zone_id}.tscn").open("x") as stream:
            stream.write(scene)

    # Existing H39 workspaces predate the optional loader. Only upgrade trusted v3 adapters.
    runtime = project / "scripts/modules"
    # H40 already has a registry but predates copy-on-write save slots.
    for name in ("save_3d.gd", "world_state.gd"):
        (runtime / name).write_bytes(Path(__file__).with_name(name).read_bytes())
    if not (runtime / "extension_registry.gd").exists():
        for name in (
            "extension_registry",
            "game_mode_manager",
            "room_3d",
            "zone_candidate",
            "pickup_3d",
            "navigation_3d",
        ):
            path = runtime / f"{name}.gd"
            if name == "extension_registry" or path.exists():
                path.write_bytes(Path(__file__).with_name(path.name).read_bytes())
