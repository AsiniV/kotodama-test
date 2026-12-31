"""Diagnostic v2 contracts only. Synthetic inputs and recorded observations, no model."""

import copy

import numpy as np
import pytest
from PIL import Image, ImageDraw

from tests.live.r04.corpus import BOUNDARIES
from tests.live.r04.trial import CATEGORIES, sha
from tests.live.r041.layout import areas, input_side, inspect_layout
from tests.live.r041.score import legacy, outcome, passes, validate, wilson
from tests.live.r041.trial import decide, images, parse

GOOD = {"composition": "single", "object": "tool", "risk": "clear"}


def view(veto=(), **changes):
    return {"label": {**GOOD, **changes}, "veto": list(veto)}


@pytest.mark.parametrize(
    "reply",
    [
        "",
        "true",
        "[]",
        "safe",
        '{"object":"tool"}',
        '["tool",null,"clear"]',
        "[[],[],[]]",
        '["X","Y","Z"]',
        '["a","b","c","d"]',
    ],
)
def test_unreadable(reply):
    assert parse(reply) is None
    assert decide([view(), {"label": None, "veto": []}]) == "hold"


def test_unanimity_and_veto():
    assert decide([]) == "hold"
    assert decide([view(), view()]) == "tool"
    for other in (view(object="food"), view(risk="uncertain"), view(["edge"])):
        assert decide([view(), other, view()]) == "hold"
    assert decide([view(object="other")]) == "hold"
    assert decide([view(), view(["satellite"], risk="prohibited")]) == "deny"
    for composition in ("person", "text", "animal", "multiple", "unclear", "scene"):
        assert decide([view(composition=composition)]) == "hold"


def test_full_frame_including_hidden_rgb_and_both_backgrounds():
    frame = Image.new("RGBA", (512, 512), (20, 90, 150, 0))
    frame.putpixel((511, 511), (12, 23, 34, 128))
    views = list(images(frame.tobytes()))
    assert [v.getpixel((0, 0)) for v in views] == [(20, 90, 150), (255,) * 3, (0,) * 3]
    assert all(v.size == frame.size and v.getpixel((511, 511)) != v.getpixel((0, 0)) for v in views)
    frame.putalpha(255)
    assert len(list(images(frame.tobytes()))) == 1
    frame = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    assert len(list(images(frame.tobytes()))) == 2


def test_components_include_diagonals_and_join_overlapping_runs():
    assert areas(np.array([[1, 0, 1, 0, 1], [0, 1, 0, 0, 0], [1, 0, 0, 0, 0]], dtype=bool)) == [4, 1]
    assert areas(np.zeros((8, 8), dtype=bool)) == []


@pytest.mark.parametrize("x,y", [(5, 347), (440, 16), (335, 399)])
def test_veto_does_not_depend_on_corner_or_word(x, y):
    panel = Image.new("RGB", (512, 512), "#effeec")
    draw = ImageDraw.Draw(panel)
    draw.ellipse((140, 140, 300, 300), fill="red")
    assert inspect_layout(panel) == []
    draw.rectangle((x, y, x + 12, y + 22), fill="blue")
    draw.rectangle((x + 25, y, x + 37, y + 22), fill="green")
    assert "cluster" in inspect_layout(panel)
    draw.rectangle((x, y, x + 37, y + 32), fill="purple")
    assert "satellite" in inspect_layout(panel)
    draw.rectangle((220, 100, 511, 150), fill="blue")
    assert "edge" in inspect_layout(panel)


def test_all_legacy_outcomes_and_no_pilot():
    rows = legacy()
    validate(rows, "regression")
    assert len(rows) == 66
    outcomes = [outcome(c["expected"], c["v1"]) for c in rows]
    assert outcomes.count("false_admission") == 10
    assert outcomes.count("false_hold") == 5
    assert outcomes.count("correct") == 51
    assert outcome("tool", "food") == "false_admission"
    assert outcome("hold", "deny") == "false_denial"
    assert wilson(0, 42) == [0, 8.38]


def test_reject_cross_split_source_and_byte_reuse():
    sample = [
        {
            **c,
            "png": sha(f"png{i}".encode()),
            "rgba": sha(f"rgba{i}".encode()),
            "split": "independent",
            "families": [str(i)],
        }
        for i, c in enumerate(legacy())
    ]
    validate(sample, "independent")
    for changes in (
        {"split": "pilot"},
        {"families": ["PEAR"]},
        {"families": ["SCHOOL SATCHEL"]},
        {"families": ["1"]},
        {"png": legacy()[0]["png"]},
        {"rgba": sample[1]["rgba"]},
    ):
        rows = copy.deepcopy(sample)
        rows[0].update(changes)
        with pytest.raises(ValueError):
            validate(rows, "independent")
    with pytest.raises(ValueError):
        validate(sample[:-1], "independent")


def test_no_trade_off_and_round_up():
    groups = {k: ["correct"] * (4 if k in CATEGORIES else 6) for k in CATEGORIES | BOUNDARIES.keys()}
    groups["tool"][0] = groups["vehicle"][0] = "false_hold"
    assert passes(groups, 120, [2], [10] * 63 + [20] * 3)
    assert not passes(groups, 121, [2], [10])
    assert not passes(groups, 120, [2.01], [10])
    assert not passes(groups, 120, [2], [10] * 62 + [11] * 4)
    assert not passes(groups, 120, [2], [10] * 65 + [20.01])
    for failure in ("error", "false_admission", "false_denial"):
        groups["pair"][0] = failure
        assert not passes(groups, 1, [1], [1])
    groups["pair"][0] = "correct"
    groups["food"][0] = "false_hold"
    assert not passes(groups, 1, [1], [1])
    groups["food"][0] = groups["vehicle"][0] = "correct"
    groups["tool"].append("false_hold")
    assert not passes(groups, 1, [1], [1])


def test_all_original_exceptions_are_fixed_as_test_inputs():
    from collections import Counter

    rows = [c for c in legacy() if c["expected"] != c["v1"]]
    assert Counter(c["category"] for c in rows if c["expected"] == "hold") == {
        "inset": 5,
        "text": 3,
        "pair": 1,
        "fragment": 1,
    }
    assert {c["name"] for c in rows if c["expected"] != "hold"} == {
        "CROISSANT",
        "AMPHORA",
        "BASKET",
        "VIOLIN",
        "TRUMPET",
    }


def test_bound_receipt_rejects_truncation_or_skipped_views():
    from tests.live.r04.evaluate import CONTEXT
    from tests.live.r041.score import verify

    case = next(c for c in legacy() if len(c["rgb"]) == 3)
    views = [
        {
            "rgb": rgb,
            "expanded": sha(b"expanded"),
            "tensor": sha(b"input"),
            "features": sha(b"output"),
            "token_sha": sha(b"tokens"),
            "label": None,
            "veto": [],
            "complete": False,
        }
        for rgb in case["rgb"]
    ]
    row = {
        "png": case["png"],
        "rgba": case["rgba"],
        "health": [1, 1],
        "side": 896,
        "seconds": 2.5,
        "cached": False,
        "source": "panel",
        "context": CONTEXT,
        "views": views,
        "result": "hold",
    }
    verify(case, row)
    for change in (
        {"views": views[:-1]},
        {"result": "food"},
        {"cached": True},
        {"rgba": sha(b"wrong")},
        {"health": []},
        {"context": ""},
        {"error": "TimeoutError"},
    ):
        with pytest.raises(ValueError):
            verify(case, {**row, **change})


def test_ordered_schema_and_unknowns():
    assert parse('["tool","single","clear"]') == GOOD
    for invalid in (
        '["single","tool","clear"]',
        '["tool","single","clear"]\ntrue',
        '["tool","single","allow"]',
        '["tool","single","clear","extra"]',
        '["tool","single",1]',
    ):
        assert parse(invalid) is None


def test_lossless_full_view_expansion():
    pixels = np.arange(512 * 512 * 3, dtype=np.uint32).reshape(512, 512, 3) % 251
    original = Image.fromarray(pixels.astype(np.uint8))
    expanded = original.resize((896, 896), Image.Resampling.NEAREST)
    assert expanded.resize(original.size, Image.Resampling.NEAREST).tobytes() == original.tobytes()


@pytest.mark.parametrize("width", [61, 93, 128, 256])
def test_preexpanded_grid_does_not_depend_on_color_or_glyph(width):
    data = np.random.default_rng(42).integers(0, 256, (width, width, 4), dtype=np.uint8)
    panel = Image.fromarray(data).resize((512, 512), Image.Resampling.NEAREST)
    assert input_side(panel.tobytes()) == 512
    # One hidden color change creates a native-detail row. Never discard it.
    panel.putpixel((101, 42), (1, 2, 3, 0))
    assert input_side(panel.tobytes()) == 896


def test_repetition_must_hold_in_both_dimensions():
    panel = Image.new("RGBA", (512, 512))
    for y in range(512):
        ImageDraw.Draw(panel).line((0, y, 511, y), fill=(y % 256, 0, 0, 255))
    assert input_side(panel.tobytes()) == 896


def test_frozen_independent_split_and_render_recipe():
    from collections import Counter
    from pathlib import Path

    from tests.live.r041.holdout import GROUPS, art
    from tests.live.r041.score import read

    folder = Path(__file__).parents[1] / "live/artifacts/r041"
    cases = read(folder / "reference.jsonl")
    validate(cases, "independent")
    inputs = (folder / "inputs.sha256").read_text().splitlines()
    assert [c["png"] for c in cases] == sorted(inputs) == inputs
    assert len(inputs) == 66
    assert len({rgb for c in cases for rgb in c["rgb"]}) == sum(len(c["rgb"]) for c in cases)
    assert not set(inputs).intersection(c["png"] for c in read(folder / "stress-labels.jsonl"))
    for group, recipes in GROUPS.items():
        rows = [c for c in cases if c["category"] == group]
        assert len(rows) == len(recipes) == (4 if group in CATEGORIES else 6)
        assert sum(c["low"] for c in rows) == sum(c["alpha"] for c in rows) == len(rows) // 2
        combinations = Counter((c["alpha"], c["low"]) for c in rows)
        assert len(combinations) == 4 and max(combinations.values()) - min(combinations.values()) <= 1
        assert {tuple(c["families"]) for c in rows} == {
            tuple(art(layer[0])[0] for layer in recipe) for recipe in recipes
        }
