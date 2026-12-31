"""Small stroke detection in brightness and channel bands with scale-dependent context."""

import numpy as np
from PIL import Image

from tests.live.r041.layout import input_side
from tests.live.r042.detail import boxes
from tests.live.r042.detail import magnify as smooth
from tests.live.r042.detail import proposal as luminance


def joined(image):
    """Touching glyphs can look like one component with several internal strokes."""
    if input_side(image.convert("RGBA").tobytes()) != 512:
        return None
    lum = np.asarray(image.convert("L"))
    options = []
    for index, channel in enumerate(np.asarray(image).transpose(2, 0, 1)):
        mask = (channel >= 64) & (channel < 128) & (lum < 128)
        for x, y, r, b, n in boxes(mask):
            h, w = b - y, r - x
            if 20 <= h <= 64 and h <= w <= 2.5 * h and 0.25 * w * h <= n <= 0.65 * w * h:
                patch = mask[y:b, x:r]
                transitions = np.diff(patch, axis=0).sum() + np.diff(patch, axis=1).sum()
                complexity = transitions / (w + h)
                if complexity >= 2.5:
                    options.append((complexity, x, y, r, b, index))
    if not options:
        return None
    _, x, y, r, b, index = max(options)
    size = round((r - x) * 1.25)
    x = max(0, min(512 - size, (x + r - size) // 2))
    y = max(0, min(512 - size, (y + b - size) // 2))
    return (x, y, x + size, y + size), index


def proposal(image):
    bounds = luminance(image)
    if not bounds and input_side(image.convert("RGBA").tobytes()) != 512:
        # Keep the original luminance probe for dense views. Channel
        # quantization specifically targets replicated low-resolution strokes.
        return None
    if not bounds:
        # Split low-luminance ink from dark adjacent texture by chromatic channel.
        dark = np.asarray(image.convert("L")) < 128
        for channel in np.asarray(image).transpose(2, 0, 1):
            band = dark & (channel >= 64) & (channel < 128)
            bounds = luminance(Image.fromarray(band.astype(np.uint8) * 255))
            if bounds:
                break
    if not bounds:
        extra = joined(image)
        return extra[0] if extra else None
    x, y, r, b = bounds
    # Larger features have enough resolution to retain surrounding structure.
    if r - x > image.width // 8:
        size = min(512, 2 * (r - x))
        x = max(0, min(512 - size, (x + r - size) // 2))
        y = max(0, min(512 - size, (y + b - size) // 2))
        return x, y, x + size, y + size
    return bounds


def magnify(image, bounds):
    candidate = joined(image)
    if candidate and candidate[0] == bounds:
        # Project the same chromatic band that gave the high-transition region,
        # with ink dark on a light background, only on the supplementary input.
        plane = np.asarray(image)[:, :, candidate[1]]
        mask = (plane >= 64) & (plane < 128) & (np.asarray(image.convert("L")) < 128)
        return smooth(Image.fromarray((~mask).astype(np.uint8) * 255), bounds)
    if bounds[2] - bounds[0] > image.width // 8:
        return image.crop(bounds).resize((512, 512), Image.Resampling.BICUBIC)
    return smooth(image, bounds)
