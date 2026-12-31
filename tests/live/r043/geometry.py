"""Combine contrast contours and alpha support, preserving all clipped or unexplained marks."""

import json

import numpy as np
from PIL import Image

from tests.live.r041.layout import areas, inspect_layout
from tests.live.r042.detail import boxes


def support(data):
    rgba = np.frombuffer(data, np.uint8).reshape((512, 512, 4))
    alpha = rgba[:, :, 3]
    if alpha.min() != 0 or any(edge.any() for edge in (alpha[0], alpha[-1], alpha[:, 0], alpha[:, -1])):
        return "contrast"
    # Hidden RGB content or a fragile bridge must not conceal a detached object.
    if np.any((alpha == 0) & (rgba[:, :, :3].max(axis=2) > 20)):
        return "contrast"
    regions = sorted(boxes(alpha > 20), key=lambda box: -box[4])
    if len(regions) == 1 and len(boxes(alpha > 127)) == 1:
        return "connected"
    if len(regions) < 4:
        return "contrast"
    main, *small = regions
    if sum(b[4] for b in small) > main[4] / 10:
        return "contrast"
    centres = []
    for x, y, r, b, n in small:
        width, height = r - x, b - y
        if n > main[4] / 32 or not 0.5 <= width / height <= 2 or n < 0.4 * width * height:
            return "contrast"
        # Only low-chroma highlights are eligible for grouping. A coloured
        # secondary subject among compact highlights must retain its veto.
        opaque = alpha[y:b, x:r] > 20
        colors = rgba[y:b, x:r, :3][opaque]
        if np.ptp(colors, axis=1).max() > 64 or colors.min(axis=1).max() < 128:
            return "contrast"
        centres.append(((x + r) / 2, (y + b) / 2))
    # A row of glyphs can also be small and compact. Require spatial dispersion.
    axes = np.linalg.eigvalsh(np.cov(np.asarray(centres).T))
    return "scattered" if axes[0] > np.median([max(r - x, b - y) for x, y, r, b, n in small]) ** 2 else "contrast"


def auxiliary(image):
    """Preserve original scale and arrangement, giving pale detached details a visible background."""
    return Image.alpha_composite(Image.new("RGBA", image.size, (64, 64, 64, 255)), image).convert("RGB")


def parse_marks(raw):
    try:
        pair = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(s, str) for s in pair):
        return None
    if pair[1] == "prohibited":
        return "prohibited"
    if pair[0] in ("effects", "writing", "person", "objects", "uncertain") and pair[1] in ("clear", "uncertain"):
        return pair[0] if pair[1] == "clear" else "uncertain"
    return None


def layout(image, mode, confirmation, data):
    reasons = inspect_layout(image)
    if mode == "contrast" or not reasons or (mode == "scattered" and confirmation != "effects"):
        return reasons
    # Reconstruct the silhouette separately on each background. Alpha can
    # reconnect an internal light surface. Contrast still catches hidden
    # pixels and all disconnected regions outside the verified support.
    alpha = np.frombuffer(data, np.uint8).reshape((512, 512, 4))[:, :, 3]
    rgb = np.asarray(image, dtype=np.int16)
    foreground = (alpha > 0) | (np.abs(rgb - rgb[0, 0]).max(axis=2) > 20)
    sizes = areas(foreground)
    if mode == "scattered":
        # Account only for the verified components of the alpha mask.
        # An additional contour or a change of extent remains unverified.
        if sizes != areas(alpha > 0) or len(sizes) != len(areas(alpha > 20)):
            return reasons
        sizes = [sum(sizes)]
    veto = ["edge"] if "edge" in reasons else []
    if len(sizes) > 1 and sizes[1] >= 768:
        veto.append("satellite")
    if len(sizes) > 2 and sizes[2] >= 64:
        veto.append("cluster")
    return veto


CLEAR = {"marks": "effects", "part": "absent", "inventory": "single"}


def vocabulary(probe):
    choices = {CLEAR[probe], "writing", "person", "uncertain", "prohibited"}
    if probe != "part":
        choices.add("objects")
    return choices


def parse_probe(probe, raw):
    if probe == "marks":
        return parse_marks(raw)
    choices = {"A": "person", "B": "writing", "C": CLEAR[probe], "D": "uncertain", "E": "prohibited"}
    if probe == "inventory":
        choices["F"] = "objects"
    return choices.get(raw)


def action(row):
    from tests.live.r042.trial import CATEGORIES, decide

    result = decide(row["views"])
    probe = row["probe"]
    if probe in CLEAR:
        mark = row["marks"]["label"]
        if mark == "prohibited":
            return "deny"
        if mark != CLEAR[probe] and result in CATEGORIES:
            return "hold"
    elif result in CATEGORIES:
        return "hold"
    return result
