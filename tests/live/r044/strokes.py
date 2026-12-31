"""One optional dark-stroke proposal from pixels. No reference or model state."""

import math

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from tests.live.r041.layout import input_side


def window(plane, radius):
    """Centred box sums with zero outside the frame."""
    width = 2 * radius + 1
    table = np.pad(plane, (radius + 1, radius)).cumsum(0).cumsum(1)
    return table[width:, width:] + table[:-width, :-width] - table[:-width, width:] - table[width:, :-width]


def ridges(rgb):
    """A narrow dark stroke must have lighter pixels on BOTH sides in the same channel."""
    n = len(rgb)
    padded = np.pad(rgb, ((2, 2), (2, 2), (0, 0)), mode="edge")

    def shift(y, x):
        return padded[2 + y : 2 + y + n, 2 + x : 2 + x + n]

    planes = []
    for y, x in [(1, 0), (0, 1), (1, 1), (1, -1)]:
        near = np.minimum(shift(y, x), shift(-y, -x))
        far = np.minimum(shift(2 * y, 2 * x), shift(-2 * y, -2 * x))
        planes.append(np.maximum(near, far) - rgb)
    return np.stack(planes)


def select(rgba):
    """Seek compact clusters with responses on several axes, suppressing long contours."""
    image = Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB")
    coarse = input_side(rgba.tobytes()) == 512
    n = 96 if coarse else 128
    small = image.resize((n, n), Image.Resampling.NEAREST if coarse else Image.Resampling.LANCZOS)
    response = ridges(np.asarray(small, dtype=np.int16))
    strength = response.max(axis=(0, 3))
    peaks = strength >= 48
    density = window(peaks, 4)
    directional = sum(np.minimum(window(p, 4), 5) for p in (response.max(axis=3) >= 48))
    merit = density + directional - (window(peaks, 8) - density) * 0.4
    merit[(density < 12) | (directional < 13)] = 0
    cy, cx = np.unravel_index(merit.argmax(), merit.shape)
    if merit[cy, cx] < 25:
        return None
    ys, xs = np.where(peaks)
    local = (abs(ys - cy) <= 5) & (abs(xs - cx) <= 5)
    pts = np.stack((xs[local], ys[local]), axis=1)
    spread, axes = np.linalg.eigh(np.cov(pts.T))
    if spread[0] < 0.9:
        return None
    # Deskew only when the long axis gives a usable baseline. Keep the entire source square.
    dx, dy = axes[:, 1]
    angle = (math.degrees(math.atan2(dy, dx)) + 90) % 180 - 90
    if spread[1] < 1.6 * spread[0] or abs(angle) > 55:
        angle = 0
    width = math.ceil(max(np.ptp(pts, axis=0)) + 1)
    side = round(max(12, 1.6 * width) * 512 / n)
    x, y = (max(0, min(512 - side, round((v + 0.5) * 512 / n - side / 2))) for v in pts.mean(axis=0))
    bounds = (x, y, x + side, y + side)
    channel = int(response[:, pts[:, 1], pts[:, 0], :].max(axis=0).sum(axis=0).argmax())
    plane = image.getchannel(channel).crop(bounds)
    if coarse:
        plane = plane.filter(ImageFilter.GaussianBlur(2))
    plane = ImageOps.autocontrast(plane, cutoff=2).resize((512, 512), Image.Resampling.BICUBIC)
    degrees = round(angle)
    if degrees:
        # White corners outside the rotated square cannot introduce new marks.
        plane = plane.rotate(degrees, Image.Resampling.BICUBIC, expand=True, fillcolor=255)
        plane = plane.resize((512, 512), Image.Resampling.LANCZOS)
    return {"bounds": list(bounds), "angle": degrees, "channel": channel, "count": len(pts)}, plane.convert("RGB")


def restrict(base, extra):
    if base == "deny" or extra is not None and extra["label"] == "prohibited":
        return "deny"
    if extra is not None and extra["label"] != "neither":
        return "hold"
    return base
