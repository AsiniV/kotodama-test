"""Data-only v3 extensions. The caller supplies one private directory of module directories.

Pass modules_root to integrate_godot_project or build_model_candidate. Each child
<module_id>/ contains manifest.json and exactly its listed <asset_id>.json recipes.
Module versions and dependencies use exact x.y.z pins. Only the trusted builder turns the
verified bytes into a scene. Entry markers and exit triggers declare no routes.
"""

import hashlib
import json
import os
import stat
from contextlib import ExitStack
from dataclasses import dataclass
from functools import cached_property
from graphlib import TopologicalSorter
from pathlib import Path

from backend.schemas.agent_schemas import (
    MAX_IR3_ASSET_RECIPES,
    MAX_IR3_ENTITIES,
    AssetRecipe,
    Entity3D,
    EntityComponents3D,
    GameIRV3,
    LocalTransform3D,
    ModuleManifest3D,
    ModulePoint3D,
    RuntimeFlag3D,
)
from backend.services.godot_v3.module_api import API
from backend.services.ir_validator import validate_game_ir

ROOT = "data/modules"
MANIFEST = "manifest.json"


def _unique(pairs: list[tuple]) -> dict:
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("Duplicate JSON key in module")
    return record


def decode_object(data: bytes) -> dict:
    try:
        decoded = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
        if not isinstance(decoded, dict):
            raise ValueError("Expected a JSON object")
        return decoded
    except RecursionError as exc:
        raise ValueError("Excessive module JSON nesting") from exc


def _read(directory: int, name: str, limit: int) -> bytes:
    # Stay on this module's directory even if its path is replaced during admission.
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_mode & 0o111
                or not 0 < info.st_size <= limit):
            raise ValueError(f"Unsafe module file {name}")
        data = stream.read(info.st_size + 1)
        if len(data) != info.st_size:
            raise ValueError(f"Changed module file {name}")
        return data


@dataclass
class Module:
    manifest: ModuleManifest3D
    files: dict[str, bytes]
    recipes: list[AssetRecipe]

    @property
    def prefix(self) -> str:
        # Length framing keeps a/b_c distinct from a_b/c, even for IDs with underscores.
        name = self.manifest.module_id
        return f"m{len(name)}_{name}_"

    def qualify(self, local: str) -> str:
        value = self.prefix + local
        if len(value) > 64:
            raise ValueError(f"Module ID exceeds WorldId limit: {value}")
        return value

    def seed(self) -> dict:
        m = self.manifest
        return {
            "version": m.version,
            "sha256": hashlib.sha256(self.files[MANIFEST]).hexdigest(),
            "entry_points": [self.qualify(p.entity_id) for p in m.entry_points],
            "exit_points": [self.qualify(p.entity_id) for p in m.exit_points],
            "objects": [self.qualify(p.entity_id) for p in m.objects],
            "local_state": m.local_state,
        }

    @cached_property
    def entities(self) -> list[Entity3D]:
        m = self.manifest

        def entity(point: ModulePoint3D, components: EntityComponents3D) -> Entity3D:
            return Entity3D(
                entity_id=self.qualify(point.entity_id), zone_id=point.zone_id,
                transform=LocalTransform3D(position=point.position), components=components,
            )

        result = [entity(p, EntityComponents3D()) for p in m.entry_points]
        result.extend(entity(p, EntityComponents3D(body="trigger")) for p in m.exit_points)
        for obj in m.objects:
            interaction = obj.interactable
            if interaction:
                interaction = interaction.model_copy(update={"token_id": self.qualify(interaction.token_id)})
            result.append(entity(obj, EntityComponents3D(
                body=obj.body, asset_id=self.qualify(obj.asset_id) if obj.asset_id else None, interactable=interaction,
            )))
        return result

    def stage(self, project: Path) -> None:
        directory = project / ROOT / self.manifest.module_id
        directory.mkdir(parents=True)
        for name, data in self.files.items():
            (directory / name).write_bytes(data)


def _manifest(directory: int, name: str) -> Module:
    raw = _read(directory, MANIFEST, 128 * 1024)
    manifest = ModuleManifest3D.model_validate(decode_object(raw))
    if manifest.module_id != name:
        raise ValueError(f"Module directory {name} does not own module_id {manifest.module_id}")
    if manifest.api_version != API.api_version:
        raise ValueError(f"{name}.api_version: expected {API.api_version}")
    paths = {MANIFEST, *(resource.path for resource in manifest.resources)}
    if len(paths) != len(manifest.resources) + 1 or paths != set(os.listdir(directory)):
        raise ValueError(f"{name}: duplicate, missing or unexpected module file")
    points = [*manifest.entry_points, *manifest.exit_points, *manifest.objects]
    if len({point.entity_id for point in points}) != len(points):
        raise ValueError(f"{name}: ids.duplicate in objects or endpoints")
    assets = [obj.asset_id for obj in manifest.objects if obj.asset_id]
    if len(assets) != len(manifest.resources) or {f"{key}.json" for key in assets} != paths - {MANIFEST}:
        raise ValueError(f"{name}: asset.invalid_binding between objects and resources")
    return Module(manifest, {MANIFEST: raw}, [])


def _resources(directory: int, module: Module) -> None:
    name = module.manifest.module_id
    for resource in module.manifest.resources:
        data = _read(directory, resource.path, 64 * 1024)
        if hashlib.sha256(data).hexdigest() != resource.sha256:
            raise ValueError(f"{name}/{resource.path}: SHA-256 mismatch")
        recipe = AssetRecipe.model_validate(decode_object(data))
        if resource.path != f"{recipe.asset_id}.json":
            raise ValueError(f"{name}/{resource.path}: wrong asset_id")
        module.files[resource.path] = data
        module.recipes.append(recipe.model_copy(update={
            "asset_id": module.qualify(recipe.asset_id), "owner_id": module.qualify(recipe.owner_id),
        }))


def _order(modules: dict[str, Module], host: GameIRV3 | None) -> list[Module]:
    graph = TopologicalSorter()
    count = len(host.entities) if host else 0
    resources = len(host.asset_recipes) if host else 0
    for name, module in modules.items():
        m = module.manifest
        count += len(m.objects) + len(m.entry_points) + len(m.exit_points)
        resources += len(m.resources)
        for other, version in m.requires.items():
            if other not in modules or modules[other].manifest.version != version:
                raise ValueError(f"{name} requires {other} at version {version}")
        graph.add(name, *sorted(m.requires))
    if count > MAX_IR3_ENTITIES or resources > MAX_IR3_ASSET_RECIPES:
        raise ValueError("Modules exceed the v3 entity or asset budget")
    return [modules[name] for name in graph.static_order()]


def load_modules(root: Path, host: GameIRV3 | None = None) -> list[Module]:
    """Admit all manifests and the complete dependency graph before opening a single recipe."""
    root = root.absolute()
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    try:
        if root.resolve() != root:
            raise ValueError("Unsafe module root")
        with ExitStack() as stack:
            parent = os.open(root, flags)
            stack.callback(os.close, parent)
            names = os.listdir(parent)
            if not 1 <= len(names) <= 64:
                raise ValueError("Expected 1 to 64 modules")
            directories = {}
            for name in sorted(names):
                directories[name] = os.open(name, flags, dir_fd=parent)
                stack.callback(os.close, directories[name])
            modules = _order({name: _manifest(fd, name) for name, fd in directories.items()}, host)
            if host:
                check_namespaces(host, modules)
            for module in modules:
                _resources(directories[module.manifest.module_id], module)
            return modules
    except (OSError, RuntimeError) as exc:
        raise ValueError("Missing or unsafe module directory or file") from exc


def check_namespaces(ir: GameIRV3, modules: list[Module], *, added_zones: set[str] | None = None) -> None:
    """Never let an extension satisfy broken host references or take over a host namespace."""
    report = validate_game_ir(ir)
    if not report.ok:
        raise ValueError(report.render())
    reserved = {e.entity_id for e in ir.entities} | {r.asset_id for r in ir.asset_recipes}
    zones = {z.zone_id for z in ir.zones}
    reserved.update(zones)
    reserved.update(e.components.interactable.token_id for e in ir.entities if e.components.interactable)
    if ir.ledger:
        reserved.update(r.resource_id for r in ir.ledger.resources)
    if ir.mode_graph:
        reserved.update(t.condition.flag for t in ir.mode_graph.transitions if isinstance(t.condition, RuntimeFlag3D))
    for zone in added_zones or ():
        if zone.lower() in {key.lower() for key in reserved}:
            raise ValueError(f"Occupied extension zone {zone}")
        zones.add(zone)
    for module in modules:
        if any(key.lower().startswith(module.prefix) for key in reserved):
            raise ValueError(f"Host occupies module namespace {module.prefix}")
        for entity in module.entities:
            if entity.zone_id not in zones:
                raise ValueError(f"{entity.entity_id}: refs.missing_zone {entity.zone_id}")


def compose(ir: GameIRV3, root: Path) -> tuple[GameIRV3, list[Module]]:
    modules = load_modules(root, ir)
    combined = ir.model_copy(update={
        "entities": ir.entities + [e for m in modules for e in m.entities],
        "asset_recipes": ir.asset_recipes + [r for m in modules for r in m.recipes],
    })
    return GameIRV3.model_validate(combined), modules
