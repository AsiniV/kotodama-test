"""Look for sizeable cores connected by a narrow neck, without editing any model input."""

import numpy as np
from PIL import Image

from tests.live.r042.detail import boxes


def inspect_parts(data):
    """Call only for stable, transparent, connected silhouettes.

    Small erosion tests for weak contact. Larger separations can be
    structural parts, so use them only to propose an additional view.
    """
    alpha = np.frombuffer(data, np.uint8).reshape((512, 512, 4))[:, :, 3]
    summed = np.pad(alpha > 127, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    subregions = []
    for width in (3, 7, 15, 31):
        core = (
            summed[width:, width:] + summed[:-width, :-width] - summed[:-width, width:] - summed[width:, :-width]
        ) == width**2
        regions = sorted(boxes(core), key=lambda q: -q[4])
        if len(regions) < 2:
            continue
        if width <= 7 and regions[1][4] >= 768:
            return True, None
        for x, y, r, b, n in regions[1:]:
            w, h = r - x + width - 1, b - y + width - 1
            if n >= 64 and (n**0.5 + width - 1) ** 2 >= 768 and max(w, h) <= 128 and 0.5 <= w / h <= 2:
                size = 2 * max(w, h)
                left = max(0, min(512 - size, (x + r + width - 1 - size) // 2))
                top = max(0, min(512 - size, (y + b + width - 1 - size) // 2))
                subregions.append((n, (left, top, left + size, top + size)))
    return False, max(subregions)[1] if subregions else None


def zoom_part(image, bounds):
    # Preserve color and context. This additional view never replaces a background.
    rgb = Image.alpha_composite(Image.new("RGBA", image.size, (192, 192, 192, 255)), image).convert("RGB")
    return rgb.crop(bounds).resize((512, 512), Image.Resampling.BICUBIC)


def inspection(image, mode):
    """Choose one supplementary inspection from pixels, before any response.

    Strongly separated shapes and clipped frames have a standing veto.
    Connected silhouettes can still be touching objects. A small lobe
    may be a face, so show the lobe in context at higher magnification.
    """
    from tests.live.r041.layout import inspect_layout
    from tests.live.r043.geometry import auxiliary

    if mode == "scattered":
        return "marks", auxiliary(image), None
    if mode == "connected":
        weak, bounds = inspect_parts(image.tobytes())
        if weak:
            return "neck", None, None
        if bounds:
            return "part", zoom_part(image, bounds), bounds
    rgb = auxiliary(image)
    if mode == "contrast" and inspect_layout(rgb):
        return "veto", None, None
    return "inventory", rgb, None
