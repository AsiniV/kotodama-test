"""Explicit opt-in. ComfyUI must expose the standard upload, sampler and image nodes."""
import hashlib
import os
from pathlib import Path

import pytest
from PIL import Image, ImageChops

from backend.core.config import get_settings
from backend.services.art_pipeline import _POSES
from backend.services.ir_validator import validate_game_ir


@pytest.mark.skipif(
    not os.getenv("COMFYUI_URL"), reason="Set COMFYUI_URL to a running ComfyUI with the configured checkpoint",
)
async def test_player_atlases(generate_player):
    settings = get_settings()
    print(f"ComfyUI checkpoint={settings.stable_diffusion_checkpoint} steps={settings.sd_default_steps}")
    state, _ = await generate_player()
    project = Path(state["godot_project_path"])
    ir = state["game_ir"]
    entry, = ir["asset_manifest"]
    assert entry["slot"] == "player" and entry["entity_id"] == "sprout"
    assert set(entry["clips"]) == {"idle", "walk", "attack"}
    report = validate_game_ir(ir, project_root=project)
    assert report.ok, report.render()
    poses = set()
    for name, clip in entry["clips"].items():
        path = project / clip["atlas"].removeprefix("res://")
        with Image.open(path) as atlas, Image.open(_POSES / f"{name}.png") as guide:
            w, h = clip["frame_width"], clip["frame_height"]
            assert atlas.size == (4 * w, h)
            for i in range(4):
                box = (i * w, 0, (i + 1) * w, h)
                frame = atlas.crop(box)
                alpha = frame.getchannel("A")
                assert alpha.getextrema() == (0, 255)
                poses.add(alpha.tobytes())
                # Check that diffusion painted the visible figure, even with a matching silhouette.
                difference = ImageChops.difference(frame.convert("RGB"), guide.crop(box).convert("RGB"))
                assert ImageChops.multiply(difference.convert("L"), alpha).getbbox()
                colors = [rgb for rgb, a in zip(frame.convert("RGB").getdata(), alpha.getdata()) if a]
                assert any(r > 180 and r > g > b + 40 for r, g, b in colors), "missing gold hood"
                assert any(g > 120 and b > 110 and g > r + 30 for r, g, b in colors), "missing teal"
        print(f"{name} {path.name} 4x{w}x{h} fps={clip['fps']} loop={clip['loop']} "
              f"sha256={hashlib.sha256(path.read_bytes()).hexdigest()}")
    assert len(poses) == 12
