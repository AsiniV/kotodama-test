"""Repair a private projection of an admitted v3 plan. Never infer intent from log text."""

import asyncio
import hashlib
import json
import re
import tempfile
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.schemas.agent_schemas import AssetRecipe, GameIRV3, ModulePoint3D, Transition3D, Vector3, WorldId
from backend.schemas.api_schemas import PlannedGame3D
from backend.services import generated_policy
from backend.services import godot_v3 as builder
from backend.services.godot_v3 import module_api, module_edit, module_manifest
from backend.services.godot_v3.geometry import Model
from backend.services.godot_v3.model_cache import ModelCache, read_bundle, read_file
from backend.services.godot_v3.round_trip import BlockedEntryError
from backend.services.ir_assembler import MAX_IR_RETRIES
from backend.services.ir_validator import validate_game_ir

LIMIT = min(3, MAX_IR_RETRIES)
Operation = Literal["entry_point_id", "position", "glb"]
OWNERS = {
    "refs.missing_entity": "transitions",
    "refs.wrong_zone": "transitions",
    "transitions.missing_entry": "transitions",
    "entry.floor": "layout",
    "entry.spawn": "layout",
    "asset.corrupt_glb": "models",
}


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, revalidate_instances="always")


class Patch(_Record):
    target_id: WorldId
    field: Operation
    value: WorldId | Vector3


class RepairInput(_Record):
    """One bounded, data-only request. No prompt, save, workspace or model-selected path."""

    code: str
    api_version: str = module_api.API.api_version
    game_ir: Literal[3] = 3
    fragment: Transition3D | Vector3 | AssetRecipe
    target_id: WorldId
    contract: ModulePoint3D | WorldId
    frame: bytes | None = Field(default=None, exclude=True, repr=False)


def _transitions(request: RepairInput) -> Patch:
    edge = request.fragment
    marker = request.contract
    if (not isinstance(edge, Transition3D) or not isinstance(marker, ModulePoint3D)
            or edge.source.zone_id == edge.target.zone_id or marker.zone_id != edge.target.zone_id):
        raise ValueError("Expected a contracted arrival in the destination zone")
    return Patch(target_id=edge.trigger_id, field="entry_point_id", value=marker.entity_id)


def _layout(request: RepairInput) -> Patch:
    marker = request.contract
    if not request.frame or not isinstance(request.fragment, Vector3) or not isinstance(marker, ModulePoint3D):
        raise ValueError("Missing entrance observation")
    return Patch(target_id=marker.entity_id, field="position", value=marker.position.model_dump())


def _models(request: RepairInput) -> Patch:
    recipe = request.fragment
    if not isinstance(recipe, AssetRecipe):
        raise ValueError("Missing model recipe")
    model = builder.normalize(recipe)
    if model.resource_id != request.contract:
        raise ValueError("Recipe does not own this resource")
    return Patch(target_id=recipe.asset_id, field="glb", value=model.resource_id)


def digest(project: Path) -> str:
    return hashlib.sha256(json.dumps(module_edit.file_hashes(project), sort_keys=True).encode()).hexdigest()


class Repairs:
    """The graph checkpoints only defect keys. Frames and failed logs stay with their worker attempt."""

    def __init__(self, history: list[str], consumed: int):
        self.history = history.copy()
        self.consumed = max(consumed, len(history))

    def update(self) -> dict:
        if not self.history:
            return {}
        return {"ir_repair_attempts": self.consumed, "v3_repairs": self.history}

    def propose(self, request: RepairInput, expected: Patch, input_hash: str = "") -> Patch:
        owner = OWNERS[request.code]
        signature = hashlib.sha256((request.model_dump_json() + input_hash).encode()).hexdigest()
        key = f"{request.code} {request.target_id} -> {owner} {signature}"
        if key in self.history:
            raise ValueError(f"Unchanged 3D defect: {key}")
        if self.consumed >= LIMIT:
            raise ValueError(f"3D repairs exhausted: {key}")
        self.consumed += 1
        self.history.append(key)
        handler = {"transitions": _transitions, "layout": _layout, "models": _models}[owner]
        # An owner cannot choose a different target, version, path or value.
        proposal = handler(request.model_copy(deep=True))
        generated_policy.check(proposal)
        reply = Patch.model_validate(proposal)
        if reply != expected:
            raise ValueError(f"Out-of-scope 3D repair: {key}")
        return reply

    async def check_models(self, project: Path, planned: PlannedGame3D, account_id: int | None) -> bool:
        try:
            await asyncio.to_thread(builder.check_required_models, project, planned.game_ir)
        except builder.DamagedModelError as exc:
            if isinstance(planned, module_edit.FloorEdit):
                raise  # An installed resource is part of the read-only H41 base.
            directory = builder.cache_directory(project.parent, project.parent.name, account_id)
            await self.model(project, exc.model, ModelCache(directory, await builder.blender_version()))
            return True
        return False

    async def model(self, project: Path, model: Model, cache: ModelCache) -> None:
        """Reproduce only the affected resource. Preserve the original H32 provenance and all bindings."""
        path = project / model.glb_path
        before = await asyncio.to_thread(module_edit.file_hashes, project)
        request = RepairInput(
            code="asset.corrupt_glb", fragment=model.recipe,
            target_id=model.recipe.asset_id, contract=model.resource_id,
        )
        expected = Patch(target_id=model.recipe.asset_id, field="glb", value=model.resource_id)
        patch = self.propose(request, expected, before.get(model.glb_path, "missing"))
        with tempfile.TemporaryDirectory(dir=project.parent) as temp:
            stage = Path(temp)
            recipe = stage / builder._recipe_path(patch.target_id)
            recipe.parent.mkdir(parents=True)
            recipe.write_text(model.recipe.model_dump_json())
            bundle = await builder.produce_glb(stage, model.recipe, normalized=True, cache=cache)
            _, data = await asyncio.to_thread(read_bundle, bundle, model)
        await asyncio.to_thread(_replace, project, path, before, data)
        await asyncio.to_thread(read_bundle, path.parent, model)


def _replace(project: Path, path: Path, before: dict[str, str], data: bytes) -> None:
    relative = path.relative_to(project).as_posix()
    expected = before | {relative: hashlib.sha256(data).hexdigest()}
    if expected == before:
        raise ValueError(f"Unchanged 3D repair input: {relative}")
    if path.resolve() != path or module_edit.file_hashes(project) != before:
        raise ValueError("Changed 3D candidate during repair")
    with tempfile.TemporaryDirectory(dir=project.parent) as temp:
        staged = Path(temp) / "replacement"
        staged.write_bytes(data)
        staged.replace(path)
    if module_edit.file_hashes(project) != expected:
        raise ValueError("3D repair changed unrelated files")


def _scope(planned: PlannedGame3D) -> tuple[GameIRV3, list[Transition3D]]:
    """Only new cross-zone bindings belong to this candidate. Installed modules stay pinned."""
    host = planned.game_ir
    if isinstance(planned, module_edit.FloorEdit):
        additions = [*(item.extension for item in planned.history), planned.extension]
        ir, _ = module_edit.compose_chain(host, additions)
        start = len(builder._modes(host).transitions)
        return ir, [] if planned.history else ir.mode_graph.transitions[start:]
    report = validate_game_ir(host)
    if not report.ok:
        raise ValueError(report.render())
    return host, [e for e in builder._modes(host).transitions if e.source.zone_id != e.target.zone_id]


def _marker(ir: GameIRV3, edge: Transition3D) -> ModulePoint3D:
    entity = next(e for e in ir.entities if e.entity_id == edge.entry_point_id)
    return ModulePoint3D(
        entity_id=entity.entity_id, zone_id=entity.zone_id, position=entity.transform.position.model_dump(),
    )


def check_routes(project: Path, planned: PlannedGame3D, revision: str | None, repairs: Repairs) -> bool:
    """Project the actual runtime references back into H26 validation before worker dispatch."""
    ir, edges = _scope(planned)
    edit = isinstance(planned, module_edit.FloorEdit)
    modes = project / "data/modes_3d.json"
    expected = builder._mode_data(builder._modes(planned.game_ir))
    actual = module_manifest.decode_object(read_file(modes, 1024 * 1024))
    generated_policy.check(actual)
    if edit:
        if json.dumps(actual, sort_keys=True) != expected:
            raise ValueError("Changed host routes")
        path = project / module_edit.REGISTRY
        actual = module_manifest.decode_object(read_file(path, 16 * 1024))
        generated_policy.check(actual)
        if actual.get("save_revision") != revision or actual.get("parents", []) != [
            item.run_id for item in reversed(planned.history)
        ]:
            raise ValueError("Changed extension lineage")
    else:
        path = modes

    for index, edge in enumerate(edges):
        if edit:
            record = actual["routes"][index]
            if record["trigger"] != edge.trigger_id:
                raise ValueError("Changed extension trigger")
            binding = record["edge"]
        else:
            binding = actual["routes"][edge.source.zone_id][edge.source.mode_id][edge.trigger_id]
        if binding.get("entry") == edge.entry_point_id:
            continue
        bad = Transition3D.model_validate({**edge.model_dump(), "entry_point_id": binding.get("entry")})
        draft = ir.model_copy(deep=True)
        i = ir.mode_graph.transitions.index(edge)
        draft.mode_graph.transitions[i] = bad
        report = validate_game_ir(draft)
        if (len(report.errors) != 1 or report.errors[0].path != f"mode_graph.transitions[{i}].entry_point_id"
                or OWNERS.get(report.errors[0].code) != "transitions"):
            raise ValueError("Ambiguous 3D route change")
        before = module_edit.file_hashes(project)
        request = RepairInput(
            code=report.errors[0].code, target_id=edge.trigger_id, fragment=bad, contract=_marker(ir, edge),
        )
        expected_patch = Patch(target_id=edge.trigger_id, field="entry_point_id", value=edge.entry_point_id)
        patch = repairs.propose(request, expected_patch)
        binding["entry"] = patch.value
        _replace(project, path, before, json.dumps(actual, sort_keys=True).encode())
        return True

    if not edit and json.dumps(actual, sort_keys=True) != expected:
        raise ValueError("Changed 3D transition contract")
    builder.check_module_snapshot(project)
    return False


def repair_entry(project: Path, planned: PlannedGame3D, error: BlockedEntryError, repairs: Repairs) -> None:
    """Correct a single rendered marker, only when independent physics and admitted IR disagree."""
    ir, edges = _scope(planned)
    matches = [e for e in edges if e.source.zone_id == error.source and e.target.zone_id == error.target]
    if len(matches) != 1:
        raise ValueError("No unique owned entrance") from error
    edge = matches[0]
    marker = _marker(ir, edge)
    path = project / f"scenes/zone_{marker.zone_id}.tscn"
    if isinstance(planned, module_edit.FloorEdit) and marker.zone_id == ir.start_zone_id:
        path = project / module_edit.LANDING
    before = module_edit.file_hashes(project)
    scene = read_file(path, 16 * 1024 * 1024).decode()
    header = f'[node name="Entity_{marker.entity_id}" type="Marker3D" parent="."]\nposition = '
    if scene.count(header) != 1:
        raise ValueError("Missing or ambiguous entry marker") from error
    prefix, _, tail = scene.partition(header)
    text, _, suffix = tail.partition("\n")
    match = re.fullmatch(r"Vector3\(([-+0-9.eE]+), ([-+0-9.eE]+), ([-+0-9.eE]+)\)", text)
    if not match:
        raise ValueError("Invalid marker position") from error
    current = Vector3(**dict(zip("xyz", map(float, match.groups()), strict=True)))
    expected = Patch(target_id=marker.entity_id, field="position", value=marker.position.model_dump())
    if current == expected.value:
        raise ValueError(f"Unchanged 3D entrance {marker.entity_id}: {error.reason}") from error
    request = RepairInput(
        code=f"entry.{error.reason}", target_id=marker.entity_id, fragment=current,
        frame=read_file(error.frame, 4 * 1024 * 1024), contract=marker,
    )
    patch = repairs.propose(request, expected)
    _replace(project, path, before, f"{prefix}{header}{builder._vector(patch.value)}\n{suffix}".encode())
