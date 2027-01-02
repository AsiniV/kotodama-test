"""New illustration sources. Coordinates define drawings only and never reach the worker."""

from tests.live.r041.holdout import art as glyph


def path(d, fill="none", stroke="#302742", width=2):
    return f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"/>'


def dot(x, y, radius, color):
    return f'<circle cx="{x}" cy="{y}" r="{radius}" fill="{color}"/>'


def ellipse(x, y, rx, ry, color):
    return f'<ellipse cx="{x}" cy="{y}" rx="{rx}" ry="{ry}" fill="{color}"/>'


GOLD, SKY, STEEL, RED, TEAL, INK = "#fbc149", "#9ae4ed", "#849eb4", "#e45642", "#29858d", "#302742"
WOOD, LIGHT, DARK = "#ba6741", "#ffe4ab", "#813749"
VECTORS = {
    "submarine": (
        path("M13 44L4 33V73L16 64M51 31V15H62V21H57V31", STEEL)
        + path("M34 45V31Q35 25 43 25H57L65 44Z", RED)
        + path("M11 45Q45 32 78 39C102 44 102 73 78 77Q35 81 11 63Z", GOLD)
        + path("M17 65Q58 76 90 66", stroke=RED, width=3)
        + "".join(dot(x, 54, 7, INK) + dot(x, 54, 5, SKY) + dot(x - 2, 52, 1.6, "white") for x in (38, 56, 74))
    ),
    "mining dumper": (
        path("M13 59H90V74H13Z", STEEL)
        + path("M64 60V31H80L91 52H96V69H64Z", GOLD)
        + path("M70 37H79L85 51H70Z", SKY)
        + path("M4 23H63L57 56H21Z", RED)
        + path("M3 22H69V28H5ZM19 34L25 49M34 34L37 49M49 34L48 49", GOLD, INK, 3)
        + "".join(dot(x, 72, 12, INK) + dot(x, 72, 6, STEEL) + dot(x, 72, 2, GOLD) for x in (23, 48, 80))
    ),
    "manual wheelchair": (
        path("M9 10H22L32 62H68L80 85H94", stroke=INK, width=6)
        + path("M18 18H33L40 57H23ZM31 55H73V64H31Z", TEAL)
        + path("M30 46H62V57", stroke=STEEL, width=5)
        + dot(74, 85, 8, INK)
        + dot(74, 85, 4, SKY)
        + dot(38, 65, 29, INK)
        + dot(38, 65, 24, SKY)
        + path("M16 65H61M38 43V87M22 49L54 81M22 81L54 49")
        + dot(38, 65, 6, RED)
    ),
    "open tin": (
        path("M19 36V81C19 98 81 98 81 81V36Z", STEEL)
        + ellipse(50, 36, 31, 11, "#3e5873")
        + path("M20 53Q50 64 80 53V74Q50 86 20 74Z", TEAL)
        + path("M25 67Q32 61 39 67T53 67T67 67T77 67", stroke=GOLD, width=3)
        + path("M20 34Q8 9 36 6Q64 4 74 28Q45 18 20 34Z", "#c5e0e6")
        + ellipse(37, 16, 8, 4, STEEL)
        + path("M28 42V53M28 79V84", stroke="white", width=3)
    ),
    "drawstring sack": (
        path("M39 28L24 9Q38 3 48 11L67 5L75 11L61 29C74 41 99 84 78 89Q50 98 17 89C1 71 27 36 39 28Z", "#dd985a")
        + path("M39 12L45 23M61 13L55 24M34 41L26 61M69 51L78 76", stroke=WOOD, width=4)
        + path("M36 28H63V34H36Z", RED)
        + path("M59 33Q80 49 83 36Q82 27 61 32L76 54", stroke=DARK, width=4)
        + path("M21 80Q49 87 70 82", stroke=LIGHT, width=4)
    ),
    "empty terracotta planter": (
        path("M15 27H85L72 88Q50 95 28 88Z", WOOD)
        + path("M10 22H90V37Q50 49 10 37Z", RED)
        + ellipse(50, 22, 40, 12, "#f8a865")
        + ellipse(50, 22, 34, 8, "#743735")
        + path("M25 57Q49 64 75 57M29 73Q50 80 71 73", stroke=LIGHT, width=3)
        + "".join(dot(x, y, 3, TEAL) for x, y in [(33, 66), (44, 68), (56, 68), (67, 66)])
    ),
    "metal milk churn": (
        path("M38 16V10Q50 1 62 10V16M28 37L15 41V56H28M72 37L85 41V56H72", stroke=INK, width=5)
        + path("M33 16H67V27L77 38V86Q50 97 23 86V38L33 27Z", "#b9d9de")
        + path("M29 13H71V21H29ZM22 38H78V45H22ZM22 80Q50 86 78 80V88Q50 98 22 88Z", TEAL)
        + path("M34 50V74", stroke="white", width=5)
    ),
    "paint roller": (
        path("M78 20H90V39L51 48V62", stroke=INK, width=6)
        + path("M78 20H90V39L51 48V62", stroke=STEEL, width=3)
        + path("M10 8H77Q83 18 77 32H10Q4 19 10 8Z", TEAL)
        + path("M17 14H71", stroke=SKY, width=4)
        + path("M42 57H60L58 87Q51 99 44 87Z", GOLD)
        + dot(51, 85, 3, INK)
    ),
    "soldering iron": (
        path("M6 57L17 50H48V59H17Z", STEEL)
        + path("M22 49H50V60H22Z", "#bccbd8")
        + path("M27 50V59M33 50V59M39 50V59")
        + path("M45 42H52V67H45ZM52 45H86L92 50V58L86 64H52Z", RED)
        + path("M60 49H82M60 55H82M60 61H82", stroke=DARK, width=2)
        + path("M91 54Q103 27 76 27", stroke=INK, width=5)
    ),
    "caulking gun": (
        path("M58 54L50 74H58L69 54M69 55L76 82H87L77 55Z", RED)
        + path("M74 42H94V54", stroke=INK, width=4)
        + path("M4 43L24 36V49Z", STEEL)
        + path("M23 32H68V51H23Z", LIGHT)
        + path("M18 31H24V49H66V28H77V56H18Z", TEAL)
        + path("M33 33L40 48M43 33L50 48", stroke=GOLD, width=4)
    ),
    "hand crank egg beater": (
        path("M32 29V11Q49 4 66 11V32M41 39V61M60 39V61", stroke=INK, width=5)
        + path("M28 9Q48 1 70 9V17Q50 11 28 17Z", RED)
        + dot(48, 35, 18, INK)
        + dot(48, 35, 14, STEEL)
        + path("M48 35L69 24H80", stroke=INK, width=5)
        + ellipse(78, 24, 9, 5, RED)
        + dot(48, 35, 5, GOLD)
        + "".join(
            path(f"M{x} 55c-19 39 18 53 5 0Z", {38: SKY, 57: "#d5ecfa"}[x]) + path(f"M{x+2} 57V90", stroke=STEEL)
            for x in (38, 57)
        )
    ),
    "orchestral triangle": (
        path("M46 22Q50 12 54 22L89 82Q92 89 83 89H18Q8 90 14 79L40 34", stroke=INK, width=8)
        + path("M46 22Q50 12 54 22L89 82Q92 89 83 89H18Q8 90 14 79L40 34", stroke="#9cc5d6", width=4)
        + path("M50 20C30 2 70 2 50 20Z", RED)
    ),
    "kalimba": (
        path("M19 10Q50 4 81 10L87 77Q84 98 50 94Q16 98 13 77Z", WOOD)
        + dot(50, 71, 13, INK)
        + dot(50, 71, 10, "#653539")
        + path("M21 22H79M21 33H79", stroke=DARK, width=6)
        + "".join(
            path(f"M{x} 14v{40-abs(x-50)//2}", stroke=INK, width=6)
            + path(f"M{x} 14v{40-abs(x-50)//2}", stroke="#c1ddea", width=4)
            for x in range(26, 75, 6)
        )
        + dot(26, 80, 4, LIGHT)
        + dot(74, 80, 4, LIGHT)
    ),
    "suspended gong": (
        path("M12 92V12H88V92M5 92H20M80 92H95M6 11H94", stroke=DARK, width=6)
        + path("M33 12L37 32M67 12L63 32", stroke=RED, width=3)
        + dot(50, 55, 33, INK)
        + dot(50, 55, 31, "#c97e2b")
        + dot(50, 55, 26, GOLD)
        + dot(50, 55, 10, "#b66728")
        + dot(49, 54, 7, LIGHT)
        + path("M29 44Q35 33 46 32", stroke=LIGHT, width=3)
    ),
    "bar chimes": (
        path("M10 23L50 7L90 23")
        + path("M4 21H96V30H4Z", WOOD)
        + "".join(
            path(f"M{x} 30v10")
            + path(f"M{x} 38v{60-x//2}", stroke=INK, width=6)
            + path(f"M{x} 38v{60-x//2}", stroke=GOLD, width=4)
            for x in range(10, 94, 8)
        )
    ),
    "standing cheval mirror": (
        path("M22 31V90L12 94M78 31V90L88 94M22 80H78", stroke=DARK, width=6)
        + ellipse(50, 40, 25, 36, WOOD)
        + ellipse(50, 40, 21, 32, SKY)
        + path("M36 36L53 15M38 54L63 23", stroke="white", width=4)
        + dot(22, 39, 4, GOLD)
        + dot(78, 39, 4, GOLD)
    ),
    "tufted footstool": (
        path("M18 54H32L28 83H18ZM68 52H82V83H72Z", WOOD)
        + path("M12 38H88V63Q49 70 12 63Z", DARK)
        + path("M9 41Q5 24 21 21Q34 16 50 21Q68 16 79 21Q94 23 91 41V50Q50 60 9 50Z", "#ce6397")
        + path("M14 36Q50 43 86 36", stroke=LIGHT)
        + "".join(dot(x, 39, 2.4, GOLD) for x in (24, 41, 59, 76))
    ),
    "free standing hammock": (
        path("M10 24Q22 110 90 24M3 22Q50 93 97 22", fill=TEAL)
        + path("M8 26Q22 104 92 26Q48 71 8 26Z", TEAL)
        + path("M16 36Q40 90 86 35", stroke=GOLD, width=4)
        + path("M6 18L23 80H77L94 18M26 79L20 89M74 79L80 89", stroke=WOOD, width=6)
    ),
    "crystal chandelier": (
        path(
            "M50 6V62M50 44Q11 86 12 39M50 44Q89 86 88 39M50 55Q30 84 30 55M50 55Q70 84 70 55",
            stroke="#a95e2d",
            width=5,
        )
        + "".join(
            path(f"M{x-8} {y}h16l-4 -14h-8Z", GOLD) + path(f"M{x} {y+5}v14l-4 6l4 7l4 -7l-4 -6", SKY)
            for x, y in [(12, 39), (30, 55), (70, 55), (88, 39)]
        )
        + path("M50 55V76L43 84L50 95L57 84L50 76", SKY)
        + dot(50, 31, 8, GOLD)
    ),
}


def art(name):
    if name not in VECTORS:
        return glyph(name)
    return "original " + name, (
        '<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 100 100">'
        '<g stroke="#302742" stroke-linejoin="round" stroke-linecap="round" stroke-width="2">'
        + VECTORS[name]
        + "</g></svg>"
    )
