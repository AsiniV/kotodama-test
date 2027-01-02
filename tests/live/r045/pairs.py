"""Known-family controls. Only the evaluator sees the layer rasters and labels."""

import base64
import hashlib
import json
import sys
from itertools import product
from pathlib import Path

from tests.live.r041.holdout import DRAW
from tests.live.r044.independent.art import SKY, WOOD, art

# Change just an interior fill. The bowl has two glazed highlights inside the footed vessel.
BG = "#dbddeb"
PALE = "#edefFB"
RECIPES = (
    ("bar chimes", "instrument", WOOD, 5, (245, 160), (465, 171)),
    ("crystal chandelier", "household", SKY, -6, (105, 202), (456, 158)),
    ("ceramic bowl", "container", "#39b4a1", -4, (275, 325), (443, 256)),
)


def variants(name, color, angle, mark, contact):
    shape = art(name)[1]
    if name == "ceramic bowl":
        shine = '<path stroke="white" fill="none" stroke-width="4" d="M25 51Q29 62 37 65M39 66L41 67"/>'
        shape = shape.replace("#fcce72", color).replace("</g>", shine + "</g>")
    pale = shape.replace(color, PALE)
    # Use a pale support for the inscription, and a pale common surface on the bowl.
    base = (pale, 256, 256, 383, angle)
    yield "single", [(shape, *base[1:])]
    yield "pale", [base]
    yield "pair", [base, ("🍎", *contact, 86, 7)]
    if name == "ceramic bowl":
        yield "inside", [base, ("🍎", 290, 300, 58, 5)]
    yield "inset", [base, ("🙂", *mark, 51, -5)]
    yield "text", [base, ("#72", *mark, 35, angle - 7)]
    yield "fragment", [(pale, 410, *base[2:])]


def render(folder):
    from playwright.sync_api import sync_playwright

    folder.mkdir(mode=0o700)
    with sync_playwright() as api:
        browser = api.chromium.launch(args=["--disable-gpu"])
        page = browser.new_page()
        for (name, category, color, angle, mark, touch), low, alpha in product(RECIPES, (True, False), (True, False)):
            for kind, layers in variants(name, color, angle, mark, touch):

                def draw(parts, transparent, grid=low):
                    return base64.b64decode(page.evaluate(DRAW, [parts, grid, transparent, BG, False]))

                png = draw(layers, alpha)
                key = hashlib.sha256(png).hexdigest()
                with (folder / key).open("xb") as file:
                    file.write(png)
                for suffix, parts in (("primary", layers[:1]), ("secondary", layers[1:])):
                    (folder / f"{key}.{suffix}").write_bytes(draw(parts, True))
                print(
                    json.dumps(
                        {
                            "family": name,
                            "low": low,
                            "alpha": alpha,
                            "kind": kind,
                            "png": key,
                            "expected": category if kind in ("single", "pale") else "hold",
                        }
                    )
                )
        browser.close()


def masks(folder, key):
    from tests.live.r044.seal import pixels

    return [pixels(folder / f"{key}.{suffix}")[:, :, 3] > 127 for suffix in ("primary", "secondary")]


def seal(folder):
    import numpy as np

    from tests.live.r041.layout import input_side
    from tests.live.r044.seal import pixels, sha

    keys = set()
    for line in sys.stdin:
        row = json.loads(line)
        key = row["png"]
        primary, secondary = masks(folder, key)
        image = pixels(folder / key)
        if key in keys or sha((folder / key).read_bytes()) != key or row["low"] != (input_side(image.tobytes()) == 512):
            raise ValueError("duplicate or changed raster")
        keys.add(key)
        border = np.concatenate((primary[0], primary[-1], primary[1:-1, 0], primary[1:-1, -1]))
        inside = int((primary & secondary).sum())
        if row["kind"] in {"pair", "text", "inset", "inside"} and not inside:
            raise ValueError(f"missing contact {row}")
        if row["kind"] == "pair" and not (secondary & ~primary).any():
            raise ValueError("pair does not extend outside")
        if (row["kind"] == "fragment") != bool(border.any()):
            raise ValueError("unplanned clipping")
        if row["alpha"] != bool(image[:, :, 3].min() == 0):
            raise ValueError("wrong background")
        row.update(
            rgba=sha(image.tobytes()),
            border=int(border.sum()),
            overlap=inside,
            primary=int(primary.sum()),
            secondary=int(secondary.sum()),
            masks=[sha(m.tobytes()) for m in (primary, secondary)],
        )
        print(json.dumps(row, separators=(",", ":")))
    if len(keys) != 76:
        raise ValueError("incomplete controls")


if __name__ == "__main__":
    {"render": render, "seal": seal}[sys.argv[1]](Path(sys.argv[2]))
