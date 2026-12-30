"""One periodic noise field per project. Rocks use a precoloured version for both quality levels."""

import io
import json
from pathlib import Path

from backend.schemas.agent_schemas import GameIRV3, NaturalMaterials3D


def tiles(profile: NaturalMaterials3D) -> dict[str, bytes]:
    import numpy as np
    from PIL import Image, ImageColor

    # Periodic value noise. Sample at texel centres and wrap the last cell into
    # the first, so repeated material coordinates never cross a hard seam.
    size = 128
    rng = np.random.default_rng(profile.seed)
    tile = np.zeros((size, size))
    for cells, weight in ((8, 0.50), (16, 0.26), (32, 0.16), (64, 0.08)):
        grid = rng.random((cells, cells))
        u = (np.arange(size) + 0.5) * cells / size
        i = u.astype(int)
        j = (i + 1) % cells
        t = u - i
        t = t * t * (3 - 2 * t)
        rows = grid[:, i] * (1 - t) + grid[:, j] * t
        tile += weight * (rows[i] * (1 - t[:, None]) + rows[j] * t[:, None])
    result = {}

    def add(name: str, pixels: np.ndarray) -> None:
        buffer = io.BytesIO()
        Image.fromarray(np.rint(pixels).astype("uint8")).save(buffer, "PNG")
        result[name] = buffer.getvalue()

    if profile.bake:
        add("grain.png", tile * 255)
    if profile.rocks:
        low, high = np.array([ImageColor.getrgb(color) for color in profile.stone.palette])
        # Bake contrast into the rock tile so even StandardMaterial3D needs just one sample.
        blend = 0.5 + profile.stone.noise * np.clip(2 * (tile - 0.5), -0.5, 0.5)
        rgb = low + (high - low) * blend[:, :, None]
        add("rock.png", rgb)
    return result


def stage(project: Path, ir: GameIRV3) -> None:
    profile = ir.material_profile
    if profile == "ink":
        return
    data = profile.model_dump()
    # H30's materials array validates the imported PBR originals. Keep those
    # values and the H32 cache key independent of the selected visual style.
    data["models"] = {r.owner_id: [m.kind for m in r.materials] for r in ir.asset_recipes}
    root = project / "data"
    (root / "materials_3d.json").write_text(json.dumps(data, sort_keys=True), encoding="utf-8")
    if profile.bake or profile.rocks:
        for name, data in tiles(profile).items():
            (root / name).write_bytes(data)
