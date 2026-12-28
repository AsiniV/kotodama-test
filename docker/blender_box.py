"""Trusted Blender entry point. Working directory and both filenames are worker-owned."""
import json
from pathlib import Path

import bpy

box = json.loads(Path("box.json").read_bytes())
x, y, z = box["dimensions_m"]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add(size=1)
cube = bpy.context.object
cube.dimensions = (x, z, y)  # Blender Z up, glTF and the recipe Y up.
bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
material = bpy.data.materials.new(name="Box")
rgb = bytes.fromhex(box["color"][1:])
material.diffuse_color = [*((c / 255) ** 2.2 for c in rgb), 1.0]
cube.data.materials.append(material)
result = bpy.ops.export_scene.gltf(
    filepath=str(Path("model.glb").absolute()), export_format="GLB",
    export_yup=True, export_animations=False, export_texcoords=False,
)
if result != {"FINISHED"}:
    raise RuntimeError("Blender export failed")
