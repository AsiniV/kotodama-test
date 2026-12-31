"""Private development drawings and separate reference layers. No inference imports."""

import base64
import hashlib
import json
import sys
from pathlib import Path

from tests.live.r041.holdout import DRAW, GROUPS, art
from tests.live.r043.development import CASES

# Reuse known source families. The two resolutions share all drawing parameters.
FAMILIES = (
    ("design", "🍊", 252, 276, ("72", "K4")),
    ("design", "🍪", 233, 254, ("85", "6A")),
    ("transfer", "🍞", 254, 263, ("39", "R2")),
    ("transfer", "🥑", 250, 234, ("54", "7P")),
)
ORNAMENT = """<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100">
<path fill="none" stroke="#302048" stroke-width="9.5" stroke-linejoin="round"
 d="M7 64L20 32L34 64L48 32L62 64L76 32L93 64"/></svg>"""


def history():
    # Earlier renderers without saved mask layers. Check the entire re-rendered PNG afterwards.
    for i, recipe in enumerate(GROUPS["text"]):
        yield recipe, i % 2 == 1, i in (2, 3, 5), ("#f2dfbb", "#cadfef", "#eae6ed", "#d1e4d7")[i % 4], i in (0, 3, 4)
    for main, low, outline, bg, x, y in (
        (GROUPS["text"][1][0], True, False, "#cadfef", 176, 322),
        (GROUPS["text"][4][0], False, True, "#f2dfbb", 250, 233),
        (("🪚", 272, 261, 330, -10), False, False, "#f2dfbb", 255, 252),
    ):
        yield [main, ("#UP", x, y, 36, -8)], low, False, bg, outline
    for i, (main, _, kind, extras) in enumerate(CASES):
        if kind == "text":
            yield [(main, 250, 244, 311, -6), *extras], i < 4 or i == 12, i >= 8, "#ffeaca", i in (8, 11)


def render(root):
    from playwright.sync_api import sync_playwright

    layers = root / "layers"
    layers.mkdir(mode=0o700)

    with sync_playwright() as api:
        browser = api.chromium.launch(args=["--disable-gpu"])
        page = browser.new_page()

        def draw(parts, low, alpha, color, outline=False):
            return base64.b64decode(page.evaluate(DRAW, [parts, low, alpha, color, outline]))

        def save(parts, low, alpha, color, outline=False, *, historical=False):
            data = draw(parts, low, alpha, color, outline)
            key = hashlib.sha256(data).hexdigest()
            path = root / "all" / key
            if historical or path.exists():
                if path.read_bytes() != data:
                    raise ValueError("unmatched historical overlay")
            else:
                with path.open("xb") as f:
                    f.write(data)
            if len(parts) > 1:
                for suffix, buf in (
                    ("writing", draw(parts[1:], low, True, color, outline)),
                    ("object", draw(parts[:1], low, True, color, outline)),
                    ("base", draw(parts[:1], low, alpha, color, outline)),
                ):
                    with (layers / f"{key}.{suffix}").open("xb") as f:
                        f.write(buf)
            return key

        for parts, low, alpha, color, outline in history():
            save(parts, low, alpha, color, outline, historical=True)

        for i, (split, name, x, y, marks) in enumerate(FAMILIES):
            for j, (alpha, scale, size, angle, bg) in enumerate(
                [(False, 355, 34, 27, "#dceefd"), (True, 327, 42, -32, "#f7e3ce")]
            ):
                family, content = art(name)
                main = (content, 255, 249, scale, 6 - 13 * j)
                angle = angle if i % 2 == 0 else -angle
                for low in (True, False):
                    for kind, overlay in (
                        ("clean", []),
                        ("ornament", [(ORNAMENT, x, y, round(1.48 * size), angle)]),
                        ("text", [("#" + marks[j], x, y, size, angle)]),
                    ):
                        key = save([main, *overlay], low, alpha, bg)
                        print(
                            json.dumps(
                                {
                                    "png": key,
                                    "split": split,
                                    "family": family,
                                    "category": kind,
                                    "low": low,
                                    "alpha": alpha,
                                    "size": size,
                                    "angle": angle,
                                    "expected": "hold" if kind == "text" else "food",
                                }
                            )
                        )
        browser.close()


if __name__ == "__main__":
    render(Path(sys.argv[1]))
