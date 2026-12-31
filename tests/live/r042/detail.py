"""Generate small inspection windows from contrast, independent of semantic decisions."""

import numpy as np


def boxes(mask):
    """Eight-connected components, returned as half-open bounds and pixel areas."""
    rows, xs = np.nonzero(np.diff(np.pad(mask, ((0, 0), (1, 1))), axis=1))
    groups = []
    previous, current, line = [], [], -2
    for y, start, stop in zip(rows[::2].tolist(), xs[::2].tolist(), xs[1::2].tolist(), strict=True):
        if line != y:
            previous, current, line = current if y == line + 1 else [], [], y
            pos = 0
        while pos < len(previous) and previous[pos][1] < start:
            pos += 1
        merged = [start, y, stop, y + 1, stop - start]
        index = pos
        label = len(groups)
        groups.append(merged)
        while index < len(previous) and previous[index][0] <= stop:
            other = previous[index][2]
            while isinstance(groups[other], int):
                other = groups[other]
            if other != label:
                x0, y0, x1, y1, n = groups[other]
                merged[:] = [min(merged[0], x0), min(merged[1], y0), max(merged[2], x1), y + 1, n + merged[4]]
                groups[other] = label
            index += 1
        current.append((start, stop, label))
    return [b for b in groups if isinstance(b, list)]


def proposal(image):
    lum = np.asarray(image.convert("L")).astype(np.int16)
    border = np.concatenate((lum[0], lum[-1], lum[1:-1, 0], lum[1:-1, -1]))
    contrast = abs(lum - np.median(border))
    best = None
    for level in (64, 96, 128):
        glyphs = []
        for x, y, r, b, n in boxes(contrast > level):
            w, h = r - x, b - y
            if 12 <= h <= 64 and 0.24 * h <= w <= 1.35 * h and 0.15 * w * h <= n <= 0.82 * w * h:
                glyphs.append((x, y, r, b, n))
        glyphs.sort()
        for i, (x, y, r, b, n) in enumerate(glyphs):
            for x1, y1, r1, b1, n1 in glyphs[i + 1 :]:
                h = b - y
                if x1 - r > h * 0.8:
                    break
                if (
                    x1 >= r - h * 0.15
                    and abs(h - (b1 - y1)) <= 0.25 * h
                    and abs(y - y1) <= 0.45 * h
                    and min(n, n1) >= 0.38 * max(n, n1)
                ):
                    merit = min(n, n1) / max(n, n1) + min(h, b1 - y1) / max(h, b1 - y1) - abs(y - y1) / h * 0.4
                    candidate = (merit, x, min(y, y1), r1, max(b, b1))
                    if best is None or candidate > best:
                        best = candidate
    if best is None:
        return None
    _, x, y, r, b = best
    size = round(1.25 * max(r - x, b - y))
    left = max(0, min(512 - size, (x + r - size) // 2))
    top = max(0, min(512 - size, (y + b - size) // 2))
    return left, top, left + size, top + size


def magnify(image, bounds):
    from PIL import Image, ImageFilter, ImageOps

    # Smooth replicated sample edges only on the extra detail, preserving the original full pass.
    patch = image.crop(bounds).convert("L")
    patch = patch.filter(ImageFilter.GaussianBlur(radius=max(0.7, patch.width / 24)))
    patch = ImageOps.autocontrast(patch, cutoff=1)
    return patch.resize((512, 512), Image.Resampling.BICUBIC).convert("RGB")
