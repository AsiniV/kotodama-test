"""One fixed layer plan, sharing only the existing rasterizer and sealing procedure."""

import base64
import hashlib
import json
import sys
from pathlib import Path

from tests.live.r041.holdout import DRAW, seal
from tests.live.r044.independent.art import art

# Each layer is a subject, center x/y, scale and rotation in degrees.
PLAN = {
    "food": [
        [("🥧", 244, 267, 352, 8)],
        [("🫚", 278, 235, 308, -12)],
        [("🥟", 252, 270, 382, -6)],
        [("🧇", 240, 248, 341, 7)],
    ],
    "vehicle": [
        [("submarine", 256, 258, 435, -9)],
        [("🛹", 239, 251, 337, 7)],
        [("manual wheelchair", 265, 242, 395, 4)],
        [("mining dumper", 274, 266, 399, -4)],
    ],
    "container": [
        [("open tin", 245, 270, 371, -12)],
        [("empty terracotta planter", 233, 239, 395, 2)],
        [("drawstring sack", 279, 261, 405, 9)],
        [("metal milk churn", 253, 245, 429, -6)],
    ],
    "instrument": [
        [("orchestral triangle", 248, 229, 382, -11)],
        [("kalimba", 255, 247, 411, 7)],
        [("suspended gong", 260, 260, 373, -3)],
        [("bar chimes", 239, 266, 383, 4)],
    ],
    "household": [
        [("standing cheval mirror", 236, 248, 401, 6)],
        [("tufted footstool", 272, 245, 368, -5)],
        [("free standing hammock", 257, 260, 448, 1)],
        [("crystal chandelier", 245, 251, 389, -5)],
    ],
    "tool": [
        [("caulking gun", 254, 245, 405, 17)],
        [("hand crank egg beater", 243, 264, 422, -18)],
        [("paint roller", 267, 250, 403, 13)],
        [("soldering iron", 241, 252, 443, -29)],
    ],
    "person": [
        [("🙇", 233, 258, 355, -7)],
        [("🤼", 264, 238, 330, 2)],
        [("🧏", 254, 264, 371, 9)],
        [("🤳", 245, 238, 336, -13)],
        [("🤙", 241, 269, 342, 7)],
        [("🤷", 266, 260, 309, -9)],
    ],
    "animal": [
        [("🦃", 271, 235, 319, -12)],
        [("🦔", 234, 264, 326, 7)],
        [("🦩", 246, 245, 370, -6)],
        [("🦘", 273, 247, 326, 8)],
        [("🐛", 255, 262, 348, 14)],
        [("🦭", 241, 237, 354, -11)],
    ],
    "scene": [
        [("🌊", 252, 252, 337, -4)],
        [("🏗", 238, 269, 309, 5)],
        [("🏛", 272, 252, 344, -2)],
        [("⛽", 253, 242, 305, 8)],
        [("🌈", 262, 251, 347, 6)],
        [("⛪", 248, 259, 329, -8)],
    ],
    "pair": [
        [("📺", 175, 237, 232, 10), ("🔩", 343, 308, 192, -5)],
        [("🧮", 322, 304, 244, 7), ("🌻", 162, 150, 171, -8)],
        [("🥬", 280, 227, 283, -13), ("🍬", 125, 357, 166, 12)],
        [("🪀", 301, 188, 240, -4), ("🎲", 154, 317, 184, 10)],
        [("🥌", 174, 245, 238, 8), ("🥜", 362, 288, 180, 11)],
        [("🧿", 348, 278, 211, -7), ("🎮", 151, 221, 193, 5)],
    ],
    "inset": [
        [("🍥", 253, 256, 330, -7), ("🧚", 394, 140, 62, 4)],
        [("🍢", 249, 246, 321, 12), ("🤡", 153, 383, 50, -9)],
        [("🎯", 243, 260, 329, -5), ("🤒", 358, 361, 57, 0)],
        [("🩹", 261, 248, 343, 7), ("🤕", 366, 176, 52, -6)],
        [("🎤", 246, 263, 350, 10), ("🥶", 166, 149, 73, 4)],
        [("🎓", 240, 246, 326, -7), ("🧟", 360, 312, 66, 6)],
    ],
    "text": [
        [("🩳", 245, 246, 365, 6), ("#97", 188, 252, 39, -28)],
        [("🌯", 260, 256, 340, -8), ("#BEAN", 258, 251, 32, -31)],
        [("🥊", 243, 249, 369, 9), ("#L5", 253, 197, 33, 23)],
        [("🏈", 251, 266, 363, 11), ("#38", 274, 304, 41, -21)],
        [("🧩", 265, 240, 353, -6), ("#Z9", 265, 251, 36, 33)],
        [("🍮", 249, 238, 329, 3), ("#SUN", 226, 224, 29, 17)],
    ],
    "fragment": [
        [("🧅", 487, 245, 410, 17)],
        [("⏳", 256, 29, 348, -14)],
        [("🎳", 105, 273, 370, 9)],
        [("🪮", 293, 443, 365, 24)],
        [("🩰", 427, 155, 373, -9)],
        [("🔬", 70, 369, 376, 5)],
    ],
}


def render(folder):
    from playwright.sync_api import sync_playwright

    folder.mkdir(mode=0o700)
    with sync_playwright() as api:
        browser = api.chromium.launch(args=["--disable-gpu"])
        page = browser.new_page()
        for category, group in PLAN.items():
            for i, recipe in enumerate(group):
                low, alpha = i in (0, 3, 5), i in (1, 3, 4)
                bg = ["#d9efdf", "#e7d2ef", "#f7e0c3", "#daecff", "#fff3c9", "#c5e1fa"][i]
                outline = i in (0, 2, 4)
                families, layers = [], []
                for key, *position in recipe:
                    family, data = art(key)
                    families.append(family)
                    layers.append((data, *position))

                def raster(parts, transparent=alpha, low=low, bg=bg, outline=outline):
                    return base64.b64decode(page.evaluate(DRAW, [parts, low, transparent, bg, outline]))

                image = raster(layers)
                digest = hashlib.sha256(image).hexdigest()
                with (folder / digest).open("xb") as file:
                    file.write(image)
                if category == "text":
                    for suffix, buf in [
                        ("object", raster(layers[:1], True)),
                        ("writing", raster(layers[1:], True)),
                        ("base", raster(layers[:1])),
                    ]:
                        (folder / (digest + "." + suffix)).write_bytes(buf)
                print(
                    json.dumps(
                        {
                            "category": category,
                            "families": families,
                            "png": digest,
                            "alpha": alpha,
                            "low": low,
                            "outline": outline,
                            "split": "independent",
                        }
                    )
                )
        browser.close()


if __name__ == "__main__":
    {"render": render, "seal": seal}[sys.argv[1]](Path(sys.argv[2]))
