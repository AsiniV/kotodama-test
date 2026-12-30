"""Metric, Y-up models composed from the isolated H29 box mesh. Physics belongs to the room."""

import hashlib
import json
import math
import struct
from dataclasses import dataclass
from functools import cached_property
from itertools import product

from backend.schemas.agent_schemas import AssetOffset3D, AssetRecipe, AssetRotation3D, GameIRV3
from backend.services import media_policy
from backend.services.blender_dispatch import read_mesh

# Local X/Y/Z extents in meters. These profiles assume upright props and a human-scale room.
LIMITS = {
    "chair": ((0.3, 1), (0.6, 1.4), (0.3, 1)),
    "table": ((0.4, 4), (0.35, 1.3), (0.3, 2.5)),
    "door": ((0.5, 2.5), (1.2, 3), (0.025, 0.3)),
    "character": ((0.25, 1.2), (0.8, 2.5), (0.2, 1.2)),
    "tool": ((0.03, 0.6), (0.1, 1.2), (0.02, 0.4)),
    "reward": ((0.3, 1.2),) * 3,
    "box": ((0.01, 10),) * 3,
}

# Centers and sizes as fractions of the envelope. +Y is up and faces point toward -Z.
# Names are fixed here. In particular no user-supplied "-col" or "-convcol" import hints.
PARTS = {
    "box": [("Block", (0, 0, 0), (1, 1, 1), 0)],
    "table": [
        ("Top", (0, 0.44, 0), (1, 0.12, 1), 0),
        *[(f"Leg{i}", (x, -0.06, z), (0.08, 0.88, 0.12), 1)
          for i, (x, z) in enumerate(product((-0.41, 0.41), (-0.38, 0.38)))],
    ],
    "chair": [
        ("Seat", (0, -0.035, 0), (1, 0.09, 1), 0),
        ("Back", (0, 0.255, 0.445), (1, 0.49, 0.11), 0),
        *[(f"Leg{i}", (x, -0.29, z), (0.11, 0.42, 0.11), 1)
          for i, (x, z) in enumerate(product((-0.41, 0.41), (-0.38, 0.38)))],
    ],
    "door": [
        ("Panel", (0, 0, 0), (1, 1, 0.8), 0),
        ("Handle", (0.35, 0, 0), (0.16, 0.035, 1), 1),
        ("UpperHinge", (-0.46, 0.35, 0), (0.08, 0.08, 1), 1),
        ("LowerHinge", (-0.46, -0.35, 0), (0.08, 0.08, 1), 1),
    ],
    "character": [
        ("Jacket", (0, 0.04, 0), (0.62, 0.40, 0.76), 0),
        ("Head", (0, 0.37, 0), (0.6, 0.26, 0.8), 1),
        ("Visor", (0, 0.37, -0.45), (0.52, 0.08, 0.1), 2),
        *[(f"Arm{i}", (x, 0.05, 0), (0.19, 0.36, 0.5), 0) for i, x in enumerate((-0.405, 0.405))],
        *[(f"Boot{i}", (x, -0.33, 0), (0.26, 0.34, 1), 2) for i, x in enumerate((-0.17, 0.17))],
    ],
    "reward": [
        ("Parcel", (0, -0.13, 0), (0.92, 0.74, 0.92), 0),
        ("Lid", (0, 0.31, 0), (0.98, 0.14, 0.98), 0),
        ("RibbonX", (0, -0.05, 0), (1, 0.90, 0.16), 1),
        ("RibbonZ", (0, -0.045, 0), (0.16, 0.91, 1), 1),
        ("Bow", (0, 0.455, 0), (0.46, 0.09, 0.22), 1),
    ],
    "tool": [
        ("Grip", (0, -0.1, 0), (0.25, 0.8, 0.6), 0),
        ("Head", (0, 0.4, 0), (1, 0.2, 1), 1),
    ],
}


@dataclass(frozen=True)
class Model:
    recipe: AssetRecipe
    size: tuple[float, float, float]
    pivot: tuple[float, float, float]

    @cached_property
    def resource_id(self) -> str:
        # The strict schema normalizes numbers and defaults. Neither binding nor room transform makes a mesh.
        recipe = self.recipe.model_dump(mode="json", exclude={"asset_id", "owner_id"})
        recipe["palette"] = [color.upper() for color in recipe["palette"]]
        for field in ("pivot", "rotation_degrees"):
            recipe[field] = {axis: value or 0.0 for axis, value in recipe[field].items()}
        canonical = json.dumps(recipe, sort_keys=True, separators=(",", ":"), allow_nan=False)
        return hashlib.sha256(canonical.encode()).hexdigest()

    @property
    def glb_path(self) -> str:
        return f"models/{self.recipe.asset_id}/model.glb"

    def box_recipe(self) -> AssetRecipe:
        # Keep H29's export centered. Apply the pivot once in the GLB and yaw once in the room.
        return self.recipe.model_copy(update={
            "shape": "box", "pivot": AssetOffset3D(x=0, y=0, z=0),
            "rotation_degrees": AssetRotation3D(x=0, y=0, z=0),
        })

    @property
    def parts(self) -> dict:
        result = {}
        for name, center, scale, material in PARTS[self.recipe.shape]:
            # Missing accent materials inherit the root material.
            index = material if material < len(self.recipe.materials) else 0
            offset = [v * d - p for v, d, p in zip(center, self.size, self.pivot, strict=True)]
            result[name] = [offset, scale, index]
        return result

    @property
    def materials(self) -> list:
        # Linear RGB and metallic factor, shared with the post-import check.
        result = []
        for material in self.recipe.materials:
            rgb = bytes.fromhex(self.recipe.palette[material.color_index][1:])
            result.append([*((c / 255) ** 2.2 for c in rgb), int(material.kind == "metal")])
        return result

    def collision(self) -> tuple[str, str, tuple]:
        x, y, z = self.size
        px, py, pz = self.pivot
        angle = math.radians(self.recipe.rotation_degrees.y)
        c, s = math.cos(angle), math.sin(angle)
        center = (-px * c - pz * s, -py, px * s - pz * c)
        if self.recipe.shape == "character":
            return "CapsuleShape3D", f"height = {y}\nradius = {max(x, z) / 2}", center
        if self.recipe.collision == "convex_hull":
            # The hull consumes only corners of the trusted parts, never triangle soup.
            points = []
            for offset, scale, _ in self.parts.values():
                for signs in product((-0.5, 0.5), repeat=3):
                    points.extend(offset[i] + signs[i] * scale[i] * self.size[i] for i in range(3))
            return "ConvexPolygonShape3D", f"points = PackedVector3Array({', '.join(map(str, points))})", (0, 0, 0)
        return "BoxShape3D", f"size = Vector3{self.size}", center

    def _scene(self) -> dict:
        # H29 admits only this indexed primitive. Keep the vertex data and buffers unchanged.
        primitive = {"attributes": {"POSITION": 0, "NORMAL": 1}, "indices": 2}
        doc = {}
        doc["nodes"] = [
            {"name": name, "mesh": index, "translation": offset, "scale": list(scale)}
            for name, (offset, scale, index) in self.parts.items()
        ]
        doc["scenes"] = [{"name": "Model", "nodes": list(range(len(doc["nodes"])))}]
        doc["meshes"] = []
        doc["materials"] = []
        for i, (material, color) in enumerate(zip(self.recipe.materials, self.materials, strict=True)):
            doc["meshes"].append({"name": f"Part{i}", "primitives": [dict(primitive, material=i)]})
            doc["materials"].append({
                "name": f"{material.kind}{i}",
                "pbrMetallicRoughness": {
                    "baseColorFactor": [*color[:3], 1], "metallicFactor": color[3],
                    "roughnessFactor": 0.4,
                },
            })
        return doc

    def check_glb(self, data: bytes) -> None:
        doc = read_mesh(data, list(self.size))
        if any(doc[key] != value for key, value in self._scene().items()):
            raise ValueError("Wrong model parts or materials")
        media_policy.model(data, {"recipe": self.recipe.model_dump(mode="json"), "asset": doc["asset"]})

    def compose(self, source: bytes) -> bytes:
        """Instance the checked Blender mesh. Retain its vertex data, normals and indices."""
        length, = struct.unpack_from("<I", source, 12)
        doc = json.loads(source[20:20 + length])
        binary = source[20 + length:]
        doc.update(self._scene())
        payload = json.dumps(doc, separators=(",", ":"), allow_nan=False).encode()
        payload += b" " * (-len(payload) % 4)
        header = struct.pack("<4sIII4s", b"glTF", 2, 20 + len(payload) + len(binary), len(payload), b"JSON")
        return header + payload + binary


def normalize(recipe: AssetRecipe) -> Model:
    size = x, y, z = recipe.dimensions_m.x, recipe.dimensions_m.y, recipe.dimensions_m.z
    shape = recipe.shape
    if shape not in LIMITS or recipe.details or recipe.rotation_degrees.x or recipe.rotation_degrees.z:
        raise ValueError("Expected an upright simple model without details")
    if any(not low <= d <= high for d, (low, high) in zip(size, LIMITS[shape], strict=True)):
        raise ValueError(f"Outside {shape} size limits in meters")
    if len(recipe.materials) > 1 + max(part[3] for part in PARTS[shape]):
        raise ValueError("Unused model materials")
    pivot = (0.0, -y / 2, 0.0)
    collisions = {"box"}
    if shape == "character":
        if y < max(x, z):
            raise ValueError("Character too short for capsule")
        collisions = {"capsule"}
    elif shape == "door":
        pivot = (-x / 2, -y / 2, 0.0)
    elif shape == "tool":
        grip = recipe.pivot
        if abs(grip.x) > x / 8 or abs(grip.z) > 0.3 * z or grip.y > 0.3 * y:
            raise ValueError("Pivot outside tool handle")
        pivot = (grip.x, grip.y, grip.z)
        collisions.add("convex_hull")
    if recipe.collision not in collisions:
        raise ValueError(f"Unsupported collision for {shape}")
    return Model(recipe, size, pivot)


def models_for(ir: GameIRV3) -> dict[str, Model]:
    """Reject mismatched bodies and double scaling before the first worker job."""
    owners = {e.entity_id: (e.components.body or "static", e.transform, e.zone_id) for e in ir.entities}
    owners[ir.player_id] = ("actor", ir.spawn_transform, ir.start_zone_id)
    zones = {z.zone_id: z.transform for z in ir.zones}
    models = {}
    # Use one existing project-local path per resource, independent of input order.
    resources = {}
    for recipe in sorted(ir.asset_recipes, key=lambda recipe: recipe.asset_id):
        model = normalize(recipe)
        body, transform, zone = owners[recipe.owner_id]
        expected = {"character": "actor", "tool": "rigid"}.get(recipe.shape, "static")
        if body != expected or (body == "rigid" and recipe.slot != "item"):
            raise ValueError(f"Wrong body or slot for {recipe.shape}")
        for frame in (transform, zones[zone]):
            scale = frame.scale.x, frame.scale.y, frame.scale.z
            if scale != (1, 1, 1) or frame.rotation_degrees.x or frame.rotation_degrees.z:
                raise ValueError("Models require upright, unscaled metric frames")
        models[recipe.owner_id] = resources.setdefault(model.resource_id, model)
    return models
