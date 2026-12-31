"""Conservative layout veto for plain-background artwork. Never returns an item class."""

import numpy as np


def areas(mask):
    """Eight-connected components via overlapping runs on successive scanlines."""
    sizes = []
    parent = []

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    rows, ends = np.nonzero(np.diff(np.pad(mask, ((0, 0), (1, 1))), axis=1))
    previous, current, line = [], [], -2
    for y, start, stop in zip(rows[::2].tolist(), ends[::2].tolist(), ends[1::2].tolist(), strict=True):
        if line != y:
            previous, current, line = current if y == line + 1 else [], [], y
            pos = 0
        while pos < len(previous) and previous[pos][1] < start:
            pos += 1
        node = len(sizes)
        sizes.append(stop - start)
        parent.append(node)
        index = pos
        while index < len(previous) and previous[index][0] <= stop:
            other = root(previous[index][2])
            if other != node:
                parent[other] = node
                sizes[node] += sizes[other]
                sizes[other] = 0
            index += 1
        current.append((start, stop, node))
    return sorted((size for size in sizes if size), reverse=True)


def components(image):
    rgb = np.asarray(image).astype(np.int16)
    edge = np.concatenate((rgb[0], rgb[-1], rgb[1:-1, 0], rgb[1:-1, -1]))
    bg = np.median(edge, axis=0)
    foreground = np.abs(rgb - bg).max(axis=2) > 20
    clipped = int((np.abs(edge - bg).max(axis=1) > 20).sum())
    return clipped, areas(foreground)


def inspect_layout(image):
    clipped, sizes = components(image)
    reasons = []
    if clipped >= 8:
        reasons.append("edge")
    if len(sizes) > 1 and sizes[1] >= 768:
        reasons.append("satellite")
    if len(sizes) > 2 and sizes[2] >= 64:
        reasons.append("cluster")
    return reasons


def input_side(rgba):
    """Do not magnify a raster that already repeats every source row and column.

    Detect exact replication, including nonuniform pixel sizes and hidden colors.
    This selects only the encoder scale. Never reduce or exclude a view.
    """
    pixels = np.frombuffer(rgba, dtype=np.uint8).reshape((512, 512, 4))
    for raster in (pixels, pixels.transpose(1, 0, 2)):
        changes = np.flatnonzero(np.any(raster[:-1] != raster[1:], axis=(1, 2))) + 1
        if not len(changes) or np.any(np.diff(changes, prepend=0, append=512) < 2):
            return 896
    return 512
