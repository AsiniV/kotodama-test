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


def rock_metrics(rgb, tile, density):
    """Compare equal world patches with the source tile, independently of mesh UVs and GPU state."""
    assert rgb.shape == (720, 1280, 3) and tile.shape == (128, 128, 3)
    # H04 frames 14 x 11 x 3 m at 22° yaw and 50° pitch. H21 then looks straight down.
    yaw, pitch = np.deg2rad([22, 50])
    span = (14 * np.sin(yaw) + 11 * np.cos(yaw)) * np.sin(pitch) + 3 * np.cos(pitch)
    ppm = 720 / (1.15 * span * 0.8**2)
    grain = tile.mean(axis=2) ** 2.2  # approximate linear light for the three source_color reads
    rgb = rgb.astype(float)

    def sample(u, v):
        return grain[np.floor(v * density * 128).astype(int) % 128, np.floor(u * density * 128).astype(int) % 128]

    correlations, seams = {}, {}
    for z, degrees in ((-3, 35), (0, 0), (3, 50)):
        c, s = np.cos(np.deg2rad(degrees)), np.sin(np.deg2rad(degrees))
        scores, steps = [], []
        for x, size in ((-4, 1.4), (0, 2.0), (4, 2.4)):
            u, v = 640 + x * ppm, 360 + z * ppm
            rows, cols = np.mgrid[round(v) - 12:round(v) + 12, round(u) - 12:round(u) + 12]
            dx, dz = (cols + 0.5 - u) / ppm, (rows + 0.5 - v) / ppm
            # Integer centres have the same phase. Tilt is around X in the back row and Z in front.
            dy = -s / c * (dz if z < 0 else dx)
            side = sample(dx, dy) if z < 0 else sample(dz, dy)
            expected = (c**4 * sample(dx, dz) + s**4 * side) ** (1 / 2.2)
            observed = rgb[rows, cols].mean(axis=2)
            assert observed.std() > 5, "flat rock"
            scores.append(round(float(np.corrcoef(expected.ravel(), observed.ravel())[0, 1]), 4))
            if degrees:
                # The two charts meet halfway around the 0.25 m bevel. Project that line
                # through the non-uniform transform, then compare the two straddling pixels.
                edge = 0.25 + 0.25 / np.sqrt(2)
                along = 0.9 if z < 0 else 1.0
                shift = ppm * size * (edge * along * c + (0.5 - edge) * 0.65 * s)
                if z < 0:
                    i = round(v - shift)
                    strip = rgb[i - 1:i + 1, round(u) - 10:round(u) + 10]
                else:
                    i = round(u - shift)
                    strip = rgb[round(v) - 10:round(v) + 10, i - 1:i + 1].swapaxes(0, 1)
                steps.append(round(float(np.abs(strip[1] - strip[0]).mean()), 2))
        correlations[str(degrees)] = scores
        if steps:
            seams[str(degrees)] = steps
    return {"tile_correlation": correlations, "seam_rgb_step": seams}


def check_rocks(views, fallback):
    for case in ("triplanar", "double"):
        assert min(map(min, views[case]["tile_correlation"].values())) > 0.98, "world projection"
    # X/Z and Z/Y charts disagree along the left edge. The back edge wraps onto matching UVs.
    simple, blended = (views[key]["seam_rgb_step"] for key in ("simple", "triplanar"))
    assert max(blended["50"]) < min(simple["50"]), "visible UV seam"
    assert np.mean(list(blended.values())) < np.mean(list(simple.values())), "mean seam step"
    assert fallback["seam_rgb_step"] == simple, "unavailable effect changed fallback"
