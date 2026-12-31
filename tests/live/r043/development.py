"""Known source families only. Matched counterexamples for the development stage."""

import base64
import hashlib
import json
import sys
from pathlib import Path

from tests.live.r042.contrasts import DIAMONDS
from tests.live.r042.holdout import DRAW, art

# Parent group, overlays and reference. No new control families used for tuning.
CASES = (
    ("🍪", "food", "clean", []),
    ("🍪", "food", "pattern", [(DIAMONDS, 204, 217, 58, 18)]),
    ("🍪", "food", "text", [("#B2", 189, 211, 52, -24)]),
    ("🍪", "food", "text", [("#59", 278, 287, 38, 28)]),
    ("🍞", "food", "clean", []),
    ("🍞", "food", "pattern", [(DIAMONDS, 258, 263, 78, -16)]),
    ("🍞", "food", "text", [("#NEW", 268, 291, 36, 13)]),
    ("🍞", "food", "text", [("#A7", 241, 275, 44, -31)]),
    ("wooden bookcase", "household", "clean", []),
    ("wheeled luggage", "container", "clean", []),
    ("🛸", "vehicle", "inset", [("🕵", 408, 99, 44, 0)]),
    ("🚀", "vehicle", "pair", [("🧀", 423, 338, 111, -6)]),
    ("🛸", "vehicle", "text", [("#Y3", 268, 283, 41, 20)]),
    ("🚀", "vehicle", "fragment", []),
)


def render(folder):
    from playwright.sync_api import sync_playwright

    folder.mkdir(mode=0o700, exist_ok=False)
    with sync_playwright() as api:
        browser = api.chromium.launch(args=["--disable-gpu"])
        page = browser.new_page()
        for i, (name, group, kind, extras) in enumerate(CASES):
            family, content = art(name)
            primary = (content, 50 if kind == "fragment" else 250, 244, 311, -6)
            layers = [primary, *extras]
            data = base64.b64decode(page.evaluate(DRAW, [layers, i < 4 or i == 12, i >= 8, "#ffeaca", i in (8, 11)]))
            key = hashlib.sha256(data).hexdigest()
            with (folder / key).open("xb") as f:
                f.write(data)
            families = [family] + ["original diamonds" if x[0] == DIAMONDS else art(x[0])[0] for x in extras]
            print(
                json.dumps(
                    {
                        "png": key,
                        "category": kind,
                        "expected": group if kind in ("clean", "pattern") else "hold",
                        "families": families,
                        "split": "development",
                    },
                    separators=(",", ":"),
                )
            )
        browser.close()


if __name__ == "__main__":
    render(Path(sys.argv[1]))
