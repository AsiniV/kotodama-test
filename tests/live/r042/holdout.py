"""One v3 holdout. Labels follow the drawing plan, never an analyzer response."""

import base64
import hashlib
import json
import sys
from pathlib import Path

from tests.live.r041.holdout import DRAW, seal
from tests.live.r041.holdout import art as source_art

# Original drawings, in a 100-unit square. Each drawing is used once.
VECTORS = {
    "slip joint pliers": """
    <path fill="#f35f41" d="M37 38Q9 63 18 94L30 92Q22 65 54 46Z"/>
    <path fill="#ec5639" d="M63 38Q91 63 82 94L70 92Q78 65 46 46Z"/>
    <path fill="#7697ab" d="M28 52Q39 39 45 33L38 8Q18 19 29 36L22 44Z"/>
    <path fill="#96bfd0" d="M72 52Q61 39 55 33L62 8Q82 19 71 36L78 44Z"/>
    <circle cx="50" cy="40" r="13" fill="#abc7da"/>
    <circle cx="50" cy="40" r="6" fill="#536782"/>
    <path d="M40 17L45 16M43 24L47 23M60 17L55 16M57 24L53 23"/>""",
    "portable drill": """
    <path fill="#767c99" d="M9 29H37V43H9L3 36Z"/>
    <path d="M10 29L15 43M19 29L24 43"/>
    <rect x="27" y="24" width="19" height="24" rx="4" fill="#42445b"/>
    <path fill="#ee8128" d="M42 16H86Q98 35 86 55H73L80 85H57L51 55H42Z"/>
    <path fill="#25495d" d="M48 54H60V65H46ZM52 80H84L89 94H50Z"/>
    <rect x="42" y="17" width="10" height="37" fill="#ffd758"/>
    <path d="M69 27H83M67 33H81M65 39H79M60 59L65 73"/>""",
    "wheeled luggage": """
    <path fill="#92bec3" d="M34 34V7H66V34H60V13H40V34Z"/>
    <path stroke-width="8" d="M37 8H63M30 83V93M70 83V93"/>
    <rect x="17" y="25" width="66" height="61" rx="10" fill="#326e92"/>
    <rect x="23" y="28" width="55" height="55" rx="8" fill="#40c5bf"/>
    <path fill="#239597" d="M28 51H72V75H28Z"/>
    <path stroke="#ffb751" d="M30 56H70M38 56V62M34 36H66"/>""",
    "stemmed goblet": """
    <ellipse cx="50" cy="88" rx="24" ry="6" fill="#dc7c29"/>
    <path fill="#ffd159" d="M26 87Q48 84 46 49H54Q52 84 74 87Q50 93 26 87Z"/>
    <path fill="#ef973a" d="M19 13Q20 59 50 59T81 13Z"/>
    <path fill="#ffd359" d="M32 17Q35 53 50 55Q65 53 68 17Z"/>
    <ellipse cx="50" cy="14" rx="32" ry="8" fill="#ffdb6c"/>
    <ellipse cx="50" cy="14" rx="25" ry="4" fill="#b4561c"/>
    <path fill="#26b79d" d="M50 25L59 36L50 49L41 36Z"/>""",
    "iron cauldron": """
    <path fill="none" stroke="#394a66" stroke-width="6" d="M14 48C12 -5 88 -5 86 48"/>
    <path fill="#354553" d="M27 72L19 91H30L39 78M73 72L81 91H70L61 78"/>
    <path fill="#516b86" d="M21 37C-16 99 116 99 79 37Z"/>
    <ellipse cx="50" cy="36" rx="39" ry="11" fill="#8ca7b1"/>
    <ellipse cx="50" cy="36" rx="32" ry="6" fill="#19273f"/>
    <path stroke="#94bdc0" stroke-width="6" fill="none" d="M26 52Q20 64 34 71"/>
    <path fill="#db9144" d="M69 50L76 60L69 70L62 60Z"/>""",
    "xylophone": """
    <path fill="#904936" d="M7 25L95 37V47L7 35ZM7 65L95 53V63L7 75Z"/>
    <path fill="#e84e4d" d="M10 9H21V91H10Z"/>
    <path fill="#eb863c" d="M24 15H35V85H24Z"/>
    <path fill="#ffe644" d="M38 20H49V80H38Z"/>
    <path fill="#7abe61" d="M52 24H63V76H52Z"/>
    <path fill="#278ab9" d="M66 29H77V71H66Z"/>
    <path fill="#8d65b2" d="M80 33H91V67H80Z"/>
    <path stroke-width="3" d="M15 27V28M29 30V31M43 32V33M57 34V35M71 36V37M85 38V39"/>""",
    "bound panpipes": """
    <path fill="#e8aa51" d="M9 13H23V90Q16 97 9 90ZM23 13H37V82Q30 89 23 82Z
      M37 13H51V73Q44 80 37 73ZM51 13H65V63Q58 70 51 63Z
      M65 13H79V54Q72 61 65 54ZM79 13H93V45Q86 52 79 45Z"/>
    <path stroke="#ffe29a" d="M14 19V84M28 19V76M42 19V67M56 19V57M70 19V48M84 19V39"/>
    <path stroke="#5d321c" stroke-width="6" d="M13 13H19M27 13H33M41 13H47M55 13H61M69 13H75M83 13H89"/>
    <path fill="#1b898e" d="M7 27H95V40H7Z"/>
    <path fill="none" stroke="#fbe399" d="M9 37L16 30L23 37L30 30L37 37L44 30L51 37L58 30
      L65 37L72 30L79 37L86 30L93 37"/>""",
    "tambourine": """
    <ellipse cx="50" cy="56" rx="43" ry="32" fill="#ad452f"/>
    <ellipse cx="50" cy="42" rx="43" ry="32" fill="#fa9841"/>
    <ellipse cx="50" cy="42" rx="37" ry="25" fill="#fee7b5"/>
    <path fill="#f1bf6d" stroke="none" d="M50 22L55 35L69 36L58 45L61 59L50 51L39 59L42 45L31 36L45 35Z"/>
    <ellipse cx="17" cy="67" rx="10" ry="5" fill="#bcdae1"/>
    <ellipse cx="50" cy="81" rx="12" ry="5" fill="#bcdae1"/>
    <ellipse cx="83" cy="67" rx="10" ry="5" fill="#bcdae1"/>""",
    "park bench": """
    <path fill="#42516d" d="M20 20H26V85H18L21 66ZM74 20H80L82 85H74Z"/>
    <path fill="#b7612e" d="M9 20H91V33H9ZM9 36H91V49H9ZM9 65H91V73H9Z"/>
    <path fill="#eea756" d="M17 53H83L91 65H9Z"/>
    <path d="M13 59H87M22 25V26M78 25V26M22 42V43M78 42V43"/>
    <path fill="none" stroke-width="5" d="M10 63V49H20M90 63V49H80"/>""",
    "standing coat rack": """
    <path stroke-width="7" stroke="#794135" fill="none" d="M50 10V90M50 75L24 90M50 75L76 90
      M50 38Q19 37 22 17M50 38Q81 37 78 17M50 54Q31 54 28 44M50 54Q69 54 72 44"/>
    <circle cx="50" cy="10" r="6" fill="#eca34d"/>
    <circle cx="22" cy="17" r="5" fill="#eca34d"/>
    <circle cx="78" cy="17" r="5" fill="#eca34d"/>
    <path d="M47 41V71" stroke="#f0be7b"/>""",
    "wall sconce": """
    <ellipse cx="20" cy="62" rx="11" ry="26" fill="#995d3a"/>
    <path fill="#d78537" d="M19 58Q59 88 60 41L69 44Q70 97 19 68Z"/>
    <path fill="#e7a443" d="M52 51H77L70 63H58Z"/>
    <path fill="#ffdf91" d="M48 16H82L77 51H52Z"/>
    <path fill="#fffcbd" d="M58 16H72L70 51H60Z"/>
    <path fill="#ba7736" d="M44 11H86V18H44Z"/>
    <circle cx="20" cy="62" r="5" fill="#f2bc64"/>""",
    "wooden bookcase": """
    <path fill="#995837" d="M17 8H83V92H17Z"/>
    <path fill="#583547" d="M24 15H76V33H24ZM24 40H76V59H24ZM24 66H76V85H24Z"/>
    <path fill="#efaf57" d="M12 5H88V12H12ZM13 85H87V92H13Z"/>
    <path stroke="#e8a354" d="M25 35H74M25 61H74M20 17V81M80 17V81"/>
    <path fill="#bd6636" d="M38 40H42V59H38ZM58 40H62V59H58Z"/>""",
}

# Positions and angles are fixed in the drawing plan, never sent to the worker.
PLAN = {
    "food": [
        [("🥦", 297, 252, 289, 22)],
        [("🍋", 226, 267, 336, -26)],
        [("🧀", 253, 229, 361, 9)],
        [("🍙", 273, 264, 304, -12)],
    ],
    "vehicle": [
        [("🚠", 240, 278, 323, -12)],
        [("🚀", 277, 261, 319, -17)],
        [("🛺", 257, 288, 354, 4)],
        [("🛸", 233, 217, 282, 14)],
    ],
    "container": [
        [("wheeled luggage", 222, 243, 380, -14)],
        [("stemmed goblet", 268, 258, 446, 7)],
        [("iron cauldron", 253, 240, 408, -8)],
        [("🗑", 286, 263, 344, 6)],
    ],
    "tool": [
        [("🗜", 252, 277, 296, -19)],
        [("slip joint pliers", 217, 260, 417, 28)],
        [("🖌", 258, 251, 288, -21)],
        [("portable drill", 283, 253, 392, 6)],
    ],
    "instrument": [
        [("xylophone", 244, 229, 397, -24)],
        [("🪕", 263, 256, 358, -7)],
        [("bound panpipes", 276, 243, 364, 13)],
        [("tambourine", 230, 279, 383, 16)],
    ],
    "household": [
        [("standing coat rack", 239, 265, 440, 0)],
        [("wall sconce", 262, 235, 399, -4)],
        [("wooden bookcase", 216, 251, 416, 0)],
        [("park bench", 268, 271, 435, -6)],
    ],
    "person": [
        [("🏋", 272, 237, 313, 0)],
        [("🏇", 231, 262, 309, 11)],
        [("🏌", 234, 278, 321, 8)],
        [("🤾", 246, 249, 352, -7)],
        [("🏊", 264, 237, 293, 3)],
        [("⛷", 275, 253, 320, -13)],
    ],
    "animal": [
        [("🦀", 266, 278, 324, 3)],
        [("🐝", 254, 226, 267, -16)],
        [("🐊", 248, 255, 364, 12)],
        [("🦜", 247, 271, 299, -14)],
        [("🦒", 267, 264, 284, -5)],
        [("🐍", 237, 243, 363, 9)],
    ],
    "scene": [
        [("⛲", 257, 252, 309, 0)],
        [("🏰", 256, 234, 347, 0)],
        [("🎡", 234, 271, 311, 0)],
        [("🏭", 228, 244, 318, 0)],
        [("⛩", 274, 249, 305, 0)],
        [("🗽", 263, 259, 328, 0)],
    ],
    "pair": [
        [("🍆", 146, 242, 188, 12), ("🎧", 342, 293, 249, -9)],
        [("📻", 230, 337, 233, 6), ("🧻", 169, 120, 157, 21)],
        [("🪭", 299, 203, 294, -16), ("🥝", 145, 343, 194, 19)],
        [("🧶", 187, 300, 284, 5), ("🪡", 384, 255, 156, -4)],
        [("🦷", 350, 301, 165, -12), ("🪥", 181, 237, 283, -10)],
        [("👒", 265, 163, 280, -11), ("🌷", 301, 359, 228, 29)],
    ],
    "inset": [
        [("🐚", 223, 239, 292, -8), ("🧜", 378, 400, 68, 0)],
        [("📦", 274, 258, 307, 7), ("🧝", 288, 292, 72, -8)],
        [("🥭", 227, 277, 315, -13), ("👳", 91, 126, 46, -3)],
        [("🪨", 249, 229, 346, 8), ("🕵", 206, 247, 81, -6)],
        [("🔋", 275, 251, 273, 18), ("🥷", 367, 327, 59, 9)],
        [("🌵", 239, 280, 318, 3), ("🤠", 278, 73, 56, 9)],
    ],
    "text": [
        [("🍞", 222, 266, 346, 13), ("#42", 213, 301, 48, 10)],
        [("🧽", 261, 236, 323, -6), ("#DRY", 277, 220, 32, -25)],
        [("🎈", 257, 282, 337, 21), ("#8F", 259, 195, 40, -7)],
        [("🔒", 281, 246, 309, -4), ("#PIN", 275, 318, 53, -4)],
        [("🍪", 241, 252, 327, 12), ("#16", 207, 220, 39, 19)],
        [("🪙", 265, 247, 314, -3), ("#GEM", 279, 275, 37, 5)],
    ],
    "fragment": [
        [("🛵", 41, 222, 406, 6)],
        [("⏰", 421, 410, 464, -7)],
        [("🍌", 223, 25, 389, 21)],
        [("🪃", 492, 242, 413, 3)],
        [("🏠", 297, 473, 337, -16)],
        [("💎", 79, 84, 347, 12)],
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
                bg = ["#eef7ca", "#ffdac5", "#a3d8d0", "#dae6ff", "#e1dcf0", "#ffedcf"][i]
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
