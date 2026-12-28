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


def _check_glb(data: bytes, dimensions: list[float]) -> None:
    """Check the closed, self-contained box profile emitted by the pinned exporter."""
    try:
        magic, version, total, length, kind = struct.unpack_from("<4sIII4s", data)
        if (magic, version, total, kind) != (b"glTF", 2, len(data), b"JSON") or length % 4:
            raise ValueError("Invalid GLB header")
        end = 20 + length
        size, kind = struct.unpack_from("<I4s", data, end)
        if kind != b"BIN\0" or size % 4 or size != len(data) - end - 8:
            raise ValueError("Invalid GLB binary chunk")
        doc = json.loads(data[20:end].decode("utf-8"))
        scene, = doc["scenes"]
        node, = doc["nodes"]
        if (doc["asset"]["version"] != "2.0" or doc["buffers"] != [{"byteLength": size}]
                or doc.keys() != {"asset", "scene", "scenes", "nodes", "materials", "meshes", "accessors",
                                  "bufferViews", "buffers"}
                or doc["scene"] != 0 or scene["nodes"] != [0] or node["mesh"] != 0):
            raise ValueError("Expected one embedded glTF scene")
        mesh, = doc["meshes"]
        primitive, = mesh["primitives"]
        if (primitive["attributes"] != {"POSITION": 0, "NORMAL": 1} or primitive["indices"] != 2
                or primitive.get("mode", 4) != 4 or primitive["material"] != 0 or len(doc["materials"]) != 1):
            raise ValueError("Expected indexed triangles")

        # The box has 24 split vertices, normals and 12 triangles. No interleaving or external data.
        offset = 0
        layout = [(5126, "VEC3", 24, 288), (5126, "VEC3", 24, 288), (5123, "SCALAR", 36, 72)]
        for i, (view, accessor, spec) in enumerate(zip(doc["bufferViews"], doc["accessors"], layout, strict=True)):
            component, element, count, length = spec
            if (view["buffer"] != 0 or view.get("byteOffset", 0) != offset or view["byteLength"] != length
                    or "byteStride" in view or accessor["bufferView"] != i or accessor.get("byteOffset", 0)
                    or "sparse" in accessor or accessor["type"] != element or accessor["componentType"] != component
                    or accessor["count"] != count):
                raise ValueError("Invalid GLB box layout")
            offset += length
        if offset != size or max(struct.unpack_from("<36H", data, len(data) - 72)) >= 24:
            raise ValueError("Invalid GLB indices")
        vertices = list(struct.iter_unpack("<3f", data[end + 8:end + 8 + 288]))
        for coords, extent in zip(zip(*vertices, strict=True), dimensions, strict=True):
            if (not all(math.isfinite(v) for v in coords)
                    or not math.isclose(max(coords) - min(coords), extent, rel_tol=1e-6)):
                raise ValueError("Wrong GLB dimensions")
    except (KeyError, IndexError, TypeError, RecursionError, struct.error) as exc:
        raise ValueError("Incomplete GLB") from exc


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
                if (report.keys() != {"status", "job_id", "version", "elapsed_ms", "size", "sha256"}
                        or report["status"] != "ok" or type(report["size"]) is not int
                        or not 0 < report["size"] <= protocol.MAX_BYTES
                        or not isinstance(report["version"], str)
                        or not re.fullmatch(r"Blender 4\.5\.\d{1,3}( LTS)?", report["version"])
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
    _check_glb(data, dimensions)
    return report, data
