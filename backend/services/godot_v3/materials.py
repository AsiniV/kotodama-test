"""H53. One fixed-size noise tile per project, shared across every natural surface."""

import json
from pathlib import Path

from backend.schemas.agent_schemas import GameIRV3


def _bake(path: Path, seed: int) -> None:
    import numpy as np
    from PIL import Image

    # Periodic value noise. Sample at texel centres and wrap the last cell into
    # the first, so repeated material coordinates never cross a hard seam.
    size = 128
    rng = np.random.default_rng(seed)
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
    Image.fromarray(np.rint(tile * 255).astype("uint8")).save(path)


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
    if profile.bake:
        _bake(root / "grain.png", profile.seed)
