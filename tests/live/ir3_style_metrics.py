"""Screen-space checks for the unmodified H33 canvas captures, also replayed offline."""

import numpy as np


def luminance(rgb):
    channels = rgb / 255.0
    linear = np.where(channels <= 0.04045, channels / 12.92, ((channels + 0.055) / 1.055) ** 2.4)
    return float(np.median(linear @ [0.2126, 0.7152, 0.0722]))


def composition(rgb, zone, zoom):
    """Use known layout and H21 zoom, independent of the scene's shader and material table."""
    height, width, _ = rgb.shape
    # The 10 x 8 m fixture spans 12.05 vertical metres, two wheel steps multiply size by .8 twice.
    ppm = height / (12.05 * (0.64 if zoom == "near" else 1))
    row, col = np.ogrid[:height, :width]
    x = (col + 0.5 - width / 2) / ppm
    if zone == "dungeon":
        x = -x
    z = (row + 0.5 - height / 2) / ppm - 1
    r, g, b = rgb.transpose(2, 0, 1)
    wood = (r > 145) & (g > 100) & (b < 140) & (x < -0.5) & (abs(z) < 0.75)
    pink = (r > 180) & (g < 125) & (b > g) & (abs(x - 1.65) < 0.6) & (abs(z) < 0.6)
    gold = (r > 185) & (g > 180) & (b < 155) & (abs(x - 1.65) < 0.6) & (abs(z) < 0.6)

    def extent(mask, cx, w, h):
        ys, xs = np.nonzero(mask)
        assert len(xs) > ppm * ppm * w * h * 0.85, "occluded silhouette"
        size = [int(np.ptp(xs)) + 1, int(np.ptp(ys)) + 1]
        assert np.allclose(size, [w * ppm, h * ppm], atol=3), size
        assert abs(float(xs.mean()) - width / 2 - ppm * cx * (-1 if zone == "dungeon" else 1)) < 3
        assert abs(float(ys.mean()) - height / 2 - ppm) < 3
        return size

    desk = extent(wood, -1.65, 1.8, 0.9)
    gift = extent(pink | gold, 1.65, 0.82, 0.82)
    # A cross, with four uncovered parcel corners. A palette histogram cannot establish this.
    dx = abs(x - 1.65)
    center = (dx < 0.36) & (abs(z) < 0.36)
    assert gold[center & (dx < 0.04)].mean() > 0.9, "vertical ribbon"
    assert gold[center & (abs(z) < 0.04)].mean() > 0.9, "horizontal ribbon"
    assert pink[center & (dx > 0.21) & (abs(z) > 0.21)].mean() > 0.9, "parcel corners"
    radius = np.maximum(dx, abs(z))
    floor = luminance(rgb[(radius > 0.48) & (radius < 0.68)])
    contrast = [(luminance(rgb[mask]) + 0.05) / (floor + 0.05) for mask in (pink, gold)]
    assert contrast[0] > 2 and contrast[1] > 4, contrast
    return {
        "table_px": desk,
        "gift_px": gift,
        "parcel_floor": round(contrast[0], 2),
        "ribbon_floor": round(contrast[1], 2),
    }


def material_patches(rgb, mode):
    """Interior 40 px squares on three top faces in the fixed 1280 × 720 comparison room."""
    assert rgb.shape == (720, 1280, 3)
    # H04 projects ±2.35 m at ~60 px/m. The overhead camera rotates by 22° and pitches down 50°.
    centers = [(500, 360), (640, 360), (780, 360)] if mode == "rts" else [(510, 320), (640, 360), (770, 400)]
    return np.array([rgb[y - 20:y + 20, x - 20:x + 20] for x, y in centers], dtype=float)


def check_surfaces(patches, name):
    """Check identity and texture separately. A swapped or flat fill must fail even with three colors."""
    mean = patches.mean(axis=(1, 2))
    texture = patches.std(axis=(1, 2)).mean(axis=1)
    if name == "ink":
        assert np.allclose(patches, mean[0], atol=1), "ink should quantize all three source colors alike"
    else:
        wood, metal, stone = mean
        assert wood[0] - wood[2] > 60 and metal[2] - metal[0] > 45 and np.ptp(stone) < 35, "material identity"
        assert min(texture) > 5, "flat material"
    return {"rgb": mean.round(2).tolist(), "texture_std": texture.round(2).tolist()}


def parameter_deltas(reference, variant, name):
    """Mean absolute channel changes per face, comparing the same camera and light."""
    delta = np.abs(variant - reference).mean(axis=(1, 2, 3))
    if name == "surface":
        assert variant[0].std(axis=(0, 1)).mean() < 1, "wood noise was not disabled"
    if name == "detail":
        assert delta[2] < 1, "unchanged stone moved"
        delta = delta[:2]
    assert min(delta) > 2, (name, delta)
    return delta.round(2).tolist()
