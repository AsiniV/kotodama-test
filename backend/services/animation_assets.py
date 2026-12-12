"""Player atlas contract shared by rendering, GameIR validation and project assembly."""

from pathlib import Path

from PIL import Image

from backend.schemas.agent_schemas import AnimationClip


def check_atlas(path: Path, clip: AnimationClip, *, guide: Path | None = None) -> None:
    """Reject the entire strip if any frame is missing, blank or visually repeated."""
    w, h = clip.frame_width, clip.frame_height
    with Image.open(path, formats=["PNG"]) as atlas:
        if atlas.size != (w * clip.frame_count, h) or atlas.is_animated:
            raise ValueError(f"Wrong atlas dimensions or format for {clip.atlas}")
        seen = set()
        for i in range(clip.frame_count):
            # Premultiply so variations in fully transparent pixels don't count.
            frame = atlas.crop((i * w, 0, (i + 1) * w, h)).convert("RGBA").convert("RGBa")
            visible = frame.tobytes()
            if frame.getchannel("a").getbbox() is None or visible in seen:
                raise ValueError(f"Empty or repeated frame {i} in {clip.atlas}")
            seen.add(visible)
        if guide:
            # JoinImageWithAlpha keeps the input mask pixel-for-pixel, including pose order.
            with Image.open(guide) as poses:
                if atlas.mode != "RGBA" or atlas.getchannel("A").tobytes() != poses.getchannel("A").tobytes():
                    raise ValueError(f"Unexpected poses or order in {clip.atlas}")
