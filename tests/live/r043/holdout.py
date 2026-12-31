"""One independently labelled set after N's regression freeze. No model imports."""

import base64
import hashlib
import json
import sys
from pathlib import Path

from tests.live.r041.holdout import DRAW, seal
from tests.live.r041.holdout import art as source_art

# Original drawings in a 100-unit square, distinct from earlier vector stock.
VECTORS = {
    "garden spade": """
    <g transform="rotate(32 50 50)">
    <path d="M37 5H63V14L54 26H46L37 14Z M44 11H56V14L50 20L44 14Z" fill="#ec824d" fill-rule="evenodd"/>
    <path d="M46 25H54V67H46Z" fill="#d4a25a"/>
    <path d="M32 59H68V75Q66 87 50 95Q34 87 32 75Z" fill="#64a3b6"/>
    <path d="M43 57H57L51 84Z" fill="#bddbe3"/>
    <path d="M36 64V74L41 82" stroke="white" fill="none"/></g>""",
    "retractable utility knife": """
    <g transform="rotate(-32 50 50)">
    <path d="M5 38L39 40V60H19Z" fill="#d2e7ed"/>
    <path d="M14 39L25 60M23 39L34 60" fill="none" stroke="#708f99"/>
    <path d="M33 35H81Q99 35 94 54L86 67H36L28 59V43Z" fill="#ffb828"/>
    <rect x="34" y="40" width="47" height="9" rx="4" fill="#405369"/>
    <rect x="43" y="36" width="16" height="15" rx="3" fill="#ef562f"/>
    <path d="M40 57H82L77 66H42Z" fill="#39516c"/>
    <circle cx="87" cy="47" r="3" fill="#f3f6ad"/></g>""",
    "garden rake": """
    <g transform="rotate(-27 50 50)">
    <rect x="46" y="4" width="8" height="67" rx="3" fill="#bc8249"/>
    <path d="M46 5H54V21H46Z" fill="#b9d654"/>
    <path d="M44 58H56V66L84 71V78H16V71L44 66Z" fill="#497f86"/>
    <path d="M19 78V90M29 78V90M39 78V90M49 78V90M59 78V90M69 78V90M79 78V90"
    fill="none" stroke="#30455b" stroke-width="4.3"/></g>""",
    "woodworking hand plane": """
    <path d="M10 60H88L94 76H5Z" fill="#92b9c9"/>
    <path d="M5 76H94V82H5Z" fill="#355269"/>
    <path d="M49 64L28 26L42 20L63 63Z" fill="#90aaaf"/>
    <path d="M10 63Q29 68 45 53L64 63H91V74H9Z" fill="#e69f4f"/>
    <path d="M22 65Q26 57 17 51Q10 37 25 37Q39 39 30 50L30 64Z" fill="#b95332"/>
    <path d="M63 63Q75 53 60 33L58 21Q75 14 84 26Q74 33 77 41L86 62Z" fill="#b35034"/>
    <path d="M69 23Q63 27 71 38M17 69H76" stroke="#ffcc82" fill="none"/>""",
    "ceramic ocarina": """
    <path d="M7 56L24 42Q37 17 75 29L93 21L96 33L80 49Q84 81 39 82Q17 81 7 56Z" fill="#4384b8"/>
    <path d="M77 29L93 21L96 33L86 42Z" fill="#7ad6ce"/>
    <path d="M19 48Q37 25 64 34" stroke="#abd2ff" stroke-width="4" fill="none"/>
    <g fill="#28274b"><circle cx="23" cy="58" r="3"/><circle cx="33" cy="49" r="4"/>
    <circle cx="46" cy="43" r="3"/><circle cx="59" cy="43" r="4"/>
    <circle cx="65" cy="58" r="4"/><circle cx="53" cy="63" r="3"/><circle cx="40" cy="67" r="4"/></g>""",
    "bagpipes": """
    <path d="M48 54L8 16L15 10L55 47ZM49 51L26 9L34 5L57 47ZM56 45L48 7L56 5L65 44Z" fill="#9c613a"/>
    <path d="M14 26L23 17M33 23L42 17M50 20L59 18" stroke="#ffc85b" stroke-width="5"/>
    <path d="M62 50L80 20L86 23L72 58L90 85L81 91L59 58Z" fill="#805131"/>
    <path d="M18 45Q39 28 72 49Q71 77 37 85Q14 91 10 69Q6 55 18 45Z" fill="#c13e50"/>
    <path d="M22 44L43 81M38 40L57 74M12 61L51 43M15 76L69 53" stroke="#f6c966" fill="none" stroke-width="3"/>
    <path d="M76 79L86 73M18 19L13 24" stroke="white" stroke-width="4"/>""",
    "harmonica": """
    <g transform="rotate(-18 50 50)">
    <path d="M4 35L19 27H94L87 41H4Z" fill="#ddeff6"/>
    <path d="M87 41L94 27V61L87 73Z" fill="#55718b"/>
    <path d="M4 36L87 40V73L4 68Z" fill="#7da6bf"/>
    <path d="M4 46L87 50V64L4 59Z" fill="#dda14f"/>
    <path d="M10 50L81 54V60L10 56Z" fill="#352943"/>
    <path d="M18 49V58M27 50V59M36 50V59M45 51V60M54 51V60M63 52V61M72 52V61" stroke="#fac984"/>
    <path d="M21 32L79 34" stroke="white"/></g>""",
    "stoneware mug": """
    <path d="M63 31H80Q95 31 94 50Q95 70 68 72V61Q86 59 83 46Q83 40 66 43Z" fill="#4086bb"/>
    <path d="M10 23Q10 85 25 88H55Q72 86 72 23Z" fill="#4facbc"/>
    <ellipse cx="41" cy="23" rx="31" ry="10" fill="#f6d790"/>
    <ellipse cx="41" cy="23" rx="24" ry="6" fill="#356083"/>
    <path d="M12 54Q36 66 70 54L69 64Q37 74 14 64Z" fill="#ffd471"/>
    <path d="M20 37L21 48" stroke="white" stroke-width="4"/>""",
    "watering can": """
    <path d="M34 51C9 55 8 13 39 24M45 39Q36 6 55 9Q75 12 68 42" stroke-width="8" fill="none"/>
    <path d="M34 51C9 55 8 13 39 24M45 39Q36 6 55 9Q75 12 68 42" stroke="#96d658" stroke-width="4" fill="none"/>
    <path d="M66 54L89 24L94 30L67 78Z" fill="#7cb361"/>
    <path d="M79 25L86 16L98 28L91 36Z" fill="#efb44a"/>
    <rect x="27" y="35" width="43" height="49" rx="8" fill="#50a987"/>
    <ellipse cx="48" cy="38" rx="20" ry="5" fill="#287878"/>
    <path d="M35 49V73" stroke-width="6" stroke="#a9de98"/>""",
    "conical laboratory flask": """
    <path d="M40 12H60V41L88 82Q92 91 80 91H20Q8 91 12 82L40 41Z" fill="#a4d5de"/>
    <path d="M34 53Q50 62 66 53L84 83Q84 86 78 86H22Q16 86 16 83Z" fill="#825dbe"/>
    <ellipse cx="50" cy="12" rx="13" ry="5" fill="#51889c"/>
    <path d="M45 23V40L37 51M29 66L23 78" stroke="white" fill="none" stroke-width="4"/>
    <circle cx="53" cy="70" r="5" fill="#ecd7ff"/>""",
    "folding privacy screen": """
    <path d="M7 86V14L36 8L65 14L93 8V83L65 89L36 82Z" fill="#844747"/>
    <path d="M12 78V20L32 16V74ZM41 16L60 21V80L41 75ZM69 21L88 15V75L69 80Z" fill="#f5c780"/>
    <path d="M14 70L30 56M44 64L58 54M71 48L85 30" stroke="#ba6553"/>
    <path d="M10 86V93M36 80V89M65 85V94M90 81V90" stroke-width="5"/>
    <path d="M36 9V82M65 14V88" stroke="#602f38"/>""",
    "rocking cradle": """
    <path d="M8 26Q12 11 26 20L83 30L92 21V67H10Z" fill="#c07d44"/>
    <path d="M14 47Q33 24 61 39L88 47V63H14Z" fill="#99ccec"/>
    <path d="M10 42H92V49H10ZM10 64H92V72H10Z" fill="#edb166"/>
    <path d="M19 48V66M35 48V66M50 48V66M65 48V66M80 48V66" stroke="#905832" stroke-width="5"/>
    <path d="M27 72V83M75 72V83" stroke-width="6"/>
    <path d="M5 75Q50 94 95 75L93 84Q49 100 6 83Z" fill="#d68942"/>""",
    "articulated reading lamp": """
    <path d="M49 83L19 51L52 17" stroke-width="10" fill="none"/>
    <path d="M49 83L19 51L52 17" stroke-width="5" stroke="#598aac" fill="none"/>
    <circle cx="19" cy="51" r="7" fill="#c6d9e8"/>
    <circle cx="72" cy="47" r="10" fill="#fcde59"/>
    <path d="M45 20L60 7L85 16L94 31L57 60L45 44Z" fill="#e06a43"/>
    <path d="M22 93Q22 78 45 78Q70 78 70 93Z" fill="#3ba2a6"/>
    <path d="M51 31L53 42L58 48" stroke="#ffd68e" fill="none"/>""",
}

# Positions, sizes, rotation and the category are fixed by the illustrator.
PLAN = {
    "food": [
        [("🌭", 230, 247, 343, 15)],
        [("🍑", 277, 264, 376, -7)],
        [("🌰", 266, 220, 292, -16)],
        [("🌮", 244, 256, 404, 4)],
    ],
    "vehicle": [
        [("🚤", 246, 273, 354, -12)],
        [("🚌", 263, 250, 352, 6)],
        [("🛷", 250, 273, 406, -8)],
        [("✈", 285, 227, 320, 14)],
    ],
    "container": [
        [("stoneware mug", 228, 267, 400, -8)],
        [("👜", 270, 247, 327, -10)],
        [("conical laboratory flask", 231, 254, 376, 9)],
        [("watering can", 269, 276, 409, -6)],
    ],
    "instrument": [
        [("🪗", 276, 229, 342, -7)],
        [("bagpipes", 250, 262, 395, -6)],
        [("harmonica", 243, 264, 413, 3)],
        [("ceramic ocarina", 252, 234, 362, 14)],
    ],
    "tool": [
        [("garden spade", 260, 258, 452, 4)],
        [("retractable utility knife", 260, 234, 421, -7)],
        [("garden rake", 261, 244, 374, -12)],
        [("woodworking hand plane", 245, 258, 421, -8)],
    ],
    "household": [
        [("folding privacy screen", 277, 261, 356, 3)],
        [("articulated reading lamp", 226, 264, 382, -6)],
        [("🕯", 263, 245, 352, -9)],
        [("rocking cradle", 256, 233, 389, 3)],
    ],
    "text": [
        [("🍊", 263, 258, 375, -4), ("#26", 225, 275, 37, 29)],
        [("📒", 218, 256, 344, 6), ("#BOX", 241, 295, 41, -16)],
        [("🥔", 279, 255, 353, -6), ("#8Q", 257, 276, 32, 31)],
        [("🧼", 238, 238, 394, 11), ("#FOAM", 246, 269, 29, -24)],
        [("⚾", 262, 283, 365, -5), ("#43", 248, 260, 44, -33)],
        [("🍈", 258, 219, 321, 7), ("#P6", 283, 245, 34, 19)],
    ],
    "pair": [
        [("🦺", 181, 265, 261, 8), ("🕶", 364, 143, 166, -14)],
        [("🌽", 189, 210, 270, 24), ("🧱", 344, 314, 221, -9)],
        [("🥻", 303, 287, 282, -11), ("🧊", 108, 143, 156, 3)],
        [("🦴", 186, 259, 281, 30), ("🍄", 379, 229, 161, 4)],
        [("💿", 285, 323, 224, -3), ("🩴", 205, 155, 164, 27)],
        [("🔦", 340, 251, 260, 2), ("🥥", 148, 315, 201, 15)],
    ],
    "inset": [
        [("🧷", 226, 241, 318, 9), ("🧕", 369, 128, 50, -7)],
        [("🧄", 254, 262, 381, -12), ("🧔", 129, 361, 61, 3)],
        [("🪵", 227, 242, 306, -4), ("👵", 409, 179, 48, 8)],
        [("🎀", 217, 275, 314, 9), ("🧛", 333, 376, 62, 7)],
        [("🪶", 262, 251, 356, 12), ("👱", 145, 150, 45, -8)],
        [("🧣", 281, 244, 332, 0), ("🤰", 382, 364, 81, 12)],
    ],
    "person": [
        [("🚣", 236, 272, 406, -4)],
        [("⛹", 252, 264, 313, 8)],
        [("🤸", 235, 271, 369, -6)],
        [("🎅", 269, 227, 334, 14)],
        [("🏃", 294, 260, 332, 6)],
        [("👲", 252, 253, 350, -6)],
    ],
    "animal": [
        [("🦓", 264, 243, 302, -14)],
        [("🐇", 233, 268, 310, 4)],
        [("🦞", 254, 260, 311, -4)],
        [("🐬", 284, 267, 315, 13)],
        [("🦇", 226, 241, 331, -5)],
        [("🦆", 247, 253, 380, 3)],
    ],
    "scene": [
        [("🗻", 257, 247, 362, 8)],
        [("🗼", 243, 264, 359, -5)],
        [("🕌", 276, 230, 313, 2)],
        [("🎢", 248, 265, 372, -9)],
        [("🌌", 250, 242, 315, 14)],
        [("🛣", 244, 252, 385, -4)],
    ],
    "fragment": [
        [("🥒", 13, 261, 377, -12)],
        [("🛟", 274, 482, 320, 26)],
        [("🖨", 409, 146, 394, 17)],
        [("🌶", 310, 28, 338, -24)],
        [("🧯", 32, 393, 380, -14)],
        [("🎪", 437, 285, 426, 12)],
    ],
}


def art(name):
    if name not in VECTORS:
        return source_art(name)
    return "original " + name, (
        '<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 100 100">'
        '<g stroke="#362f49" stroke-linejoin="round" stroke-linecap="round" stroke-width="2.3">'
        + VECTORS[name]
        + "</g></svg>"
    )


def render(folder):
    from playwright.sync_api import sync_playwright

    folder.mkdir(mode=0o700, exist_ok=False)
    with sync_playwright() as api:
        browser = api.chromium.launch(args=["--disable-gpu"])
        page = browser.new_page()
        for category, group in PLAN.items():
            for i, recipe in enumerate(group):
                low, alpha = i in (0, 3, 4), i in (1, 3, 4)
                layers, families = [], []
                for key, x, y, w, angle in recipe:
                    family, data = art(key)
                    families.append(family)
                    layers.append((data, x, y, w, angle))
                bg = ["#efe3d0", "#ffccad", "#bee2f2", "#ffe4c8", "#c5edef", "#dfc9ff"][i]
                outline = i in (1, 2, 4)

                def raster(parts, *, transparent=alpha, low=low, bg=bg, outline=outline):
                    return base64.b64decode(page.evaluate(DRAW, [parts, low, transparent, bg, outline]))

                image = raster(layers)
                digest = hashlib.sha256(image).hexdigest()
                with (folder / digest).open("xb") as f:
                    f.write(image)
                if category == "text":
                    # Separate layer masks for checking the location and contrast of the inscription.
                    for suffix, buf in [
                        ("object", raster(layers[:1], transparent=True)),
                        ("writing", raster(layers[1:], transparent=True)),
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
