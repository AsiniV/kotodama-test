"""One bounded Blender reply. The API sends no project paths and starts no subprocesses."""
import asyncio
import hashlib
import json
import math
import re
import secrets
import struct
import time

from backend.core.config import get_settings
from backend.schemas.agent_schemas import AssetRecipe
from backend.services import blender_protocol as protocol
from backend.services import godot_protocol as wire
from backend.services import media_policy


def read_mesh(data: bytes, dimensions: list[float]) -> dict:
    """Check the common embedded mesh layout before inspecting the box or composed scene."""
    try:
        magic, version, total, length, kind = struct.unpack_from("<4sIII4s", data)
        if (magic, version, total, kind) != (b"glTF", 2, len(data), b"JSON") or length % 4:
            raise ValueError("Invalid GLB header")
        end = 20 + length
        size, kind = struct.unpack_from("<I4s", data, end)
        if kind != b"BIN\0" or size % 4 or size != len(data) - end - 8:
            raise ValueError("Invalid GLB binary chunk")
        doc = json.loads(data[20:end].decode("utf-8"))
        if (doc["asset"]["version"] != "2.0" or doc["buffers"] != [{"byteLength": size}]
                or doc.keys() != {"asset", "scene", "scenes", "nodes", "materials", "meshes", "accessors",
                                  "bufferViews", "buffers"}
                or doc["scene"] != 0 or doc["asset"].keys() - {"generator", "version"}):
            raise ValueError("Expected one embedded glTF scene")
        # The box has 24 split vertices, normals and 12 triangles. No interleaving or external data.
        offset = 0
        layout = [(5126, "VEC3", 24, 288), (5126, "VEC3", 24, 288), (5123, "SCALAR", 36, 72)]
        for i, (view, accessor, spec) in enumerate(zip(doc["bufferViews"], doc["accessors"], layout, strict=True)):
            component, element, count, length = spec
            if (view["buffer"] != 0 or view.get("byteOffset", 0) != offset or view["byteLength"] != length
                    or view.keys() - {"buffer", "byteOffset", "byteLength", "target"}
                    or accessor.keys() - {"bufferView", "byteOffset", "componentType", "type", "count", "min", "max"}
                    or accessor["bufferView"] != i or accessor.get("byteOffset", 0)
                    or accessor["type"] != element or accessor["componentType"] != component
                    or accessor["count"] != count):
                raise ValueError("Invalid GLB box layout")
            offset += length
        if offset != size or max(struct.unpack_from("<36H", data, len(data) - 72)) >= 24:
            raise ValueError("Invalid GLB indices")
        binary = data[end + 8:]
        vertices = list(struct.iter_unpack("<3f", binary[:288]))
        position = doc["accessors"][0]
        for coords, extent, low, high in zip(zip(*vertices, strict=True), dimensions,
                                            position["min"], position["max"], strict=True):
            if (not math.isclose(min(coords), -extent / 2, rel_tol=1e-6)
                    or not math.isclose(max(coords), extent / 2, rel_tol=1e-6)
                    or not math.isclose(low, min(coords), rel_tol=1e-6)
                    or not math.isclose(high, max(coords), rel_tol=1e-6)
                    or any(not math.isclose(abs(v), extent / 2, rel_tol=1e-6) for v in coords)):
                raise ValueError("Wrong GLB dimensions")
        for normal in struct.iter_unpack("<3f", binary[288:576]):
            if not math.isclose(math.hypot(*normal), 1, abs_tol=1e-6):
                raise ValueError("Wrong GLB normal")
        return doc
    except (AttributeError, KeyError, IndexError, TypeError, RecursionError, OverflowError, struct.error) as exc:
        raise ValueError("Incomplete GLB") from exc


def _check_glb(data: bytes, dimensions: list[float], color: str) -> None:
    """Check the closed, self-contained box profile emitted by the pinned exporter."""
    doc = read_mesh(data, dimensions)
    try:
        scene, = doc["scenes"]
        node, = doc["nodes"]
        if scene["nodes"] != [0] or node != {"mesh": 0, "name": "Cube"}:
            raise ValueError("Expected one embedded glTF scene")
        mesh, = doc["meshes"]
        primitive, = mesh["primitives"]
        if (primitive["attributes"] != {"POSITION": 0, "NORMAL": 1} or primitive["indices"] != 2
                or primitive.keys() - {"attributes", "indices", "mode", "material"}
                or primitive.get("mode", 4) != 4 or primitive["material"] != 0 or len(doc["materials"]) != 1):
            raise ValueError("Expected indexed triangles")

        # A material may omit white (the glTF default). No textures, import hints or extensions.
        material, = doc["materials"]
        pbr = material["pbrMetallicRoughness"]
        rgba = pbr.get("baseColorFactor", [1, 1, 1, 1])
        expected = [*((c / 255) ** 2.2 for c in bytes.fromhex(color[1:])), 1]
        if (material.keys() - {"name", "doubleSided", "pbrMetallicRoughness"} or material["name"] != "Box"
                or pbr.keys() - {"baseColorFactor", "metallicFactor", "roughnessFactor"}
                or pbr.get("metallicFactor", 1) != 0 or not math.isclose(pbr["roughnessFactor"], 0.4, abs_tol=1e-6)
                or any(type(c) not in (int, float) or not math.isclose(c, v, abs_tol=1e-6)
                       for c, v in zip(rgba, expected, strict=True))):
            raise ValueError("Wrong GLB material")
    except (AttributeError, KeyError, IndexError, TypeError, RecursionError, OverflowError, struct.error) as exc:
        raise ValueError("Incomplete GLB") from exc


def check_profile(report: dict) -> str:
    version = report.get("version")
    if (not isinstance(version, str) or not re.fullmatch(r"Blender 4\.5\.\d{1,3}( LTS)?", version)
            or report.get("export") != protocol.EXPORT_SETTINGS):
        raise ValueError("Invalid Blender profile")
    return version


async def blender_version() -> str:
    """Ask the isolated worker once per build. No export or Blender process on a cache hit."""
    try:
        async with asyncio.timeout(protocol.MAX_SECONDS):
            reader, writer = await asyncio.open_unix_connection(get_settings().blender_worker_socket)
            try:
                await wire.send(writer, {"query": "profile"})
                profile = await wire.receive(reader)
                if profile.keys() != {"version", "export"} or await reader.read(1):
                    raise ValueError("Invalid Blender profile")
                return check_profile(profile)
            finally:
                writer.close()
    except TimeoutError:
        raise
    except (EOFError, OSError, asyncio.LimitOverrunError, RecursionError) as exc:
        raise ValueError("Incomplete or unavailable Blender worker") from exc


async def render_box(recipe: AssetRecipe, *, timeout: float) -> tuple[dict, bytes]:
    if (recipe.shape != "box" or recipe.details or any(recipe.pivot.model_dump().values())
            or any(recipe.rotation_degrees.model_dump().values())):
        raise ValueError("Only a centered, unrotated box without details is supported")
    dimensions = [recipe.dimensions_m.x, recipe.dimensions_m.y, recipe.dimensions_m.z]
    box = {"dimensions_m": dimensions, "color": recipe.palette[recipe.materials[0].color_index]}
    budget = min(timeout, protocol.MAX_SECONDS)
    if not math.isfinite(budget) or budget <= 0:
        raise TimeoutError
    job_id = secrets.token_hex(16)
    job = {"job_id": job_id, "deadline": time.time() + budget, "box": box}
    protocol.check_request(job)
    try:
        async with asyncio.timeout(budget):
            reader, writer = await asyncio.open_unix_connection(get_settings().blender_worker_socket)
            try:
                await wire.send(writer, job)
                report = await wire.receive(reader)
                if report.get("job_id") != job_id:
                    raise ValueError("Unrelated Blender reply")
                if report.get("status") == "timeout":
                    raise TimeoutError
                if report.get("status") == "failed" and type(report.get("exit_code")) is int:
                    raise ValueError(f"Blender exited with code {report['exit_code']}")
                check_profile(report)
                if (report.keys() != {"status", "job_id", "version", "export", "elapsed_ms", "size", "sha256"}
                        or report["status"] != "ok" or type(report["size"]) is not int
                        or not 0 < report["size"] <= protocol.MAX_BYTES
                        or type(report["elapsed_ms"]) is not int
                        or not 0 <= report["elapsed_ms"] <= protocol.MAX_SECONDS * 1000):
                    raise ValueError("Invalid Blender report")
                data = await reader.readexactly(report["size"])
                if await reader.read(1) or report["sha256"] != hashlib.sha256(data).hexdigest():
                    raise ValueError("Invalid Blender payload")
            finally:
                writer.close()
    except TimeoutError:
        raise
    except (EOFError, OSError, asyncio.LimitOverrunError, RecursionError) as exc:
        raise ValueError("Incomplete or unavailable Blender worker") from exc
    _check_glb(data, dimensions, box["color"])
    media_policy.model(data, {"recipe": recipe.model_dump(mode="json"), "version": report["version"],
                              "asset": read_mesh(data, dimensions)["asset"]})
    return report, data
