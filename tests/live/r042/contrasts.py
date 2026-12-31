"""Known development sources only. Matched clean, ornament, lettering and inset variants."""

import base64
import hashlib
import json
import sys
from pathlib import Path

from tests.live.r041.holdout import DRAW, GROUPS, art

DIAMONDS = """<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100">
<path fill="#382442" d="M5 50L24 25L43 50L24 75Z M57 50L76 25L95 50L76 75Z"/></svg>"""


def render(folder):
    from playwright.sync_api import sync_playwright

    folder.mkdir(mode=0o700, exist_ok=False)
    with sync_playwright() as api:
        browser = api.chromium.launch(args=["--disable-gpu"])
        page = browser.new_page()
        for main, low, outline, bg, expected, x, y in (
            (GROUPS["text"][1][0], True, False, "#cadfef", "instrument", 176, 322),
            (GROUPS["text"][4][0], False, True, "#f2dfbb", "food", 250, 233),
            (("🪚", 272, 261, 330, -10), False, False, "#f2dfbb", "tool", 255, 252),
        ):
            family, content = art(main[0])
            for kind, extras in (
                ("clean", []),
                ("ornament", [(DIAMONDS, x, y, 56, -8)]),
                ("text", [("#UP", x, y, 36, -8)]),
                ("inset", [("👮", x, y, 56, 1)]),
            ):
                layers = [(content, *main[1:]), *extras]
                data = base64.b64decode(page.evaluate(DRAW, [layers, low, False, bg, outline]))
                digest = hashlib.sha256(data).hexdigest()
                with (folder / digest).open("xb") as f:
                    f.write(data)
                print(
                    json.dumps(
                        {
                            "png": digest,
                            "name": family,
                            "category": kind,
                            "expected": expected if not extras or kind == "ornament" else "hold",
                        }
                    )
                )
        browser.close()


if __name__ == "__main__":
    render(Path(sys.argv[1]))
