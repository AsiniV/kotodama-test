"""Look for positive evidence of repeated parts or enclosed highlights, using pixels only."""

from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from tests.live.r041.layout import areas, inspect_layout
from tests.live.r041.trial import images
from tests.live.r043.geometry import auxiliary
from tests.live.r044.v5.inspect_png import result, sha
from tests.live.r044.v5.profile import identity


def version():
    return sha(
        bytes.fromhex(identity())
        + b"".join(
            bytes.fromhex(sha(Path(__file__).with_name(name).read_bytes()))
            for name in ("geometry.py", "worker.py", "live.py")
        )
    )


def components(mask):
    """Eight-connected scanline labels, largest first. Keep pixel ownership, unlike bounding boxes."""
    ys, xs = np.nonzero(np.diff(np.pad(mask, ((0, 0), (1, 1))), axis=1))
    runs = list(zip(ys[::2].tolist(), xs[::2].tolist(), xs[1::2].tolist(), strict=True))
    parents = list(range(len(runs)))

    def root(i):
        while i != parents[i]:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    start = 0
    for i, (y, left, right) in enumerate(runs):
        while start < i and (runs[start][0] < y - 1 or (runs[start][0] == y - 1 and runs[start][2] < left)):
            start += 1
        j = start
        while j < i and runs[j][0] == y - 1 and runs[j][1] <= right:
            parents[root(j)] = i
            j += 1
    labels = np.zeros(mask.shape, np.int32)
    sizes = {}
    for i, (y, left, right) in enumerate(runs):
        key = root(i) + 1
        labels[y, left:right] = key
        sizes[key] = sizes.get(key, 0) + right - left
    return labels, sorted(sizes, key=sizes.get, reverse=True)


def erode(mask, width):
    """Same square test as R04.3, placing each surviving sample at the window centre."""
    s = np.pad(mask, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    w = width
    core = (s[w:, w:] + s[:-w, :-w] - s[:-w, w:] - s[w:, :-w]) == w * w
    return np.pad(core, w // 2)


def contrast(image):
    rgb = np.asarray(image, dtype=np.int16)
    return abs(rgb - rgb[0, 0]).max(axis=2)


def aligned(labels, keys):
    # Siblings in a row or column on one side of their common support.
    # Require overlapping spans along the limbs, and distinct transverse centres.
    centers = np.array([np.mean(np.nonzero(labels == k), axis=1) for k in keys])
    for axis in (0, 1):
        spans = [np.nonzero(labels == k)[axis] for k in keys[1:]]
        along = centers[1:, axis] - centers[0, axis]
        if not (np.all(along > 0) or np.all(along < 0)):
            continue
        if max(p.min() for p in spans) > min(p.max() for p in spans):
            continue
        if np.all(np.diff(np.sort(centers[1:, 1 - axis])) >= 7):
            return True
    return False


def assembly(data, pixels, trace):
    alpha = pixels[:, :, 3]
    thin = areas(erode(alpha > 127, 3))
    soft = areas(erode(alpha > 20, 7))
    core = erode(alpha > 127, 7)
    sizes = areas(core)
    trace.update(core3=thin, soft7=soft, core7=sizes)
    # A point contact, a persistent sizeable split, a lone lobe or a second
    # large body is ambiguous. Use the existing cluster floor for individual
    # cores and bound the combined mass of sub-floor erosion debris.
    if len(thin) != 1 or not soft or (len(soft) > 1 and soft[1] >= 768):
        return False
    count = sum(n >= 64 for n in sizes)
    if not 4 <= count <= 32 or sum(sizes[count:]) >= 768 or 4 * sizes[1] >= sizes[0]:
        return False
    labels, keys = components(core)
    keys = keys[:count]
    if not aligned(labels, keys):
        return False
    fills = []
    for key in keys[1:]:
        colors, counts = np.unique(pixels[labels == key, :3], axis=0, return_counts=True)
        if (counts == counts.max()).sum() != 1 or counts.max() < 64:
            return False
        fills.append(colors[counts.argmax()].tolist())
    trace["fills"] = fills
    if any(f != fills[0] for f in fills):
        return False
    # A detached mark on any background or lost opaque interior stays unexplained.
    reconstructed = []
    for image in images(data):
        d = contrast(image)
        if any(len(areas(d > t)) != 1 for t in (10, 20, 30)) or np.any((alpha > 127) & (d <= 20)):
            return False
        reconstructed.append(inspect_layout(image))
    trace["reconstructed"] = reconstructed
    return True


def envelope(main):
    # Eight-connected outside is conservative even at a diagonal gap.
    labels, _ = components(~main)
    return labels != labels[0, 0]


def interior(pixels, trace):
    rgb = pixels[:, :, :3].astype(np.int16)
    if not np.all(pixels[:, :, 3] == 255):
        return False
    d = abs(rgb - rgb[0, 0]).max(axis=2)
    if d[[0, -1]].any() or d[:, [0, -1]].any():
        return False
    weak, mid, strong = (d > level for level in (10, 20, 40))
    trace["areas"] = [areas(m) for m in (weak, mid, strong)]
    if len(trace["areas"][0]) != 1 or not trace["areas"][2] or not 2 <= len(trace["areas"][1]) <= 3:
        return False
    labels, keys = components(mid)
    islands = mid & (labels != keys[0])
    # Require light specular marks on a continuous surface. A coloured,
    # dark, hollow or large insert is not explained by low contrast.
    if 10 * islands.sum() >= mid.sum() or np.any(rgb[islands] < rgb[0, 0]):
        return False
    for k in keys[1:]:
        mark = labels == k
        # A simple glint has at most one run on every row and column.
        if any(np.diff(np.pad(mark, 1), axis=ax).sum(axis=ax).max() > 2 for ax in (0, 1)):
            return False
        if np.median(rgb[mark], axis=0).min() < 235:
            return False
    high, order = components(strong)
    outline = envelope(high == order[0])
    # Require true enclosure by the main component alone at both levels.
    if np.any(islands & ~(outline & envelope(labels == keys[0]))):
        return False
    outer = envelope(weak)
    trace["enclosed"] = int(islands.sum())
    trace["contour_delta"] = int((outer ^ outline).sum())
    # Account for one antialiased edge pixel, never close a break to obtain the enclosure.
    expanded = np.asarray(Image.fromarray(outline.astype(np.uint8)).filter(ImageFilter.MaxFilter(3)))
    if np.any(outer & (expanded == 0)):
        return False
    if len(areas(erode(outer, 7))) != 1:
        return False
    # Keep every original foreground pixel and close only the verified internal
    # surface. Run the stock layout veto again on this binary silhouette.
    rebuilt = mid | envelope(labels == keys[0])
    trace["reconstructed"] = [inspect_layout(Image.fromarray(rebuilt.astype(np.uint8) * 255).convert("RGB"))]
    return True


def inspect(data, probe):
    """Propose an independent inventory inspection only with a complete pixel witness."""
    pixels = np.frombuffer(data, np.uint8).reshape((512, 512, 4))
    trace = {}
    if probe == "neck" and assembly(data, pixels, trace):
        trace["proof"] = "repetition"
    elif probe == "veto" and interior(pixels, trace):
        trace["proof"] = "enclosure"
    return trace


def inventory(data):
    return auxiliary(Image.frombytes("RGBA", (512, 512), data))


def decide(row, trace, review):
    """Re-run the unchanged v5 conjunction with the verified inventory and reconstructed support."""
    base = result(row)
    if "proof" not in trace:
        if review is not None:
            raise ValueError("unplanned inventory")
        return base
    if review is None or "marks" in row:
        raise ValueError("missing or duplicate inventory")
    veto = [v["veto"] for v in row["views"]]
    if trace["proof"] == "repetition":
        valid = row["mode"] == "connected" and row["probe"] == "neck" and all(v == ["satellite"] for v in veto)
    elif trace["proof"] == "enclosure":
        valid = (
            row["mode"] == "contrast"
            and row["probe"] == "veto"
            and veto in ([["satellite"]], [["satellite", "cluster"]])
        )
    else:
        valid = False
    if not valid:
        raise ValueError("inconsistent geometric evidence")
    views = [dict(v, veto=check) for v, check in zip(row["views"], trace["reconstructed"], strict=True)]
    revised = dict(row, probe="inventory", marks=review, views=views)
    return result(revised)
