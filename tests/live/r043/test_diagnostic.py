"""Offline v4 invariants. No renderer, worker or network access."""

import pytest
from PIL import Image, ImageDraw

from tests.live.r041.layout import inspect_layout
from tests.live.r042.score import read
from tests.live.r042.trial import images, parse
from tests.live.r043.detail import magnify, proposal
from tests.live.r043.geometry import action, layout, parse_marks, support
from tests.live.r043.inputs import HERE, prior, separate
from tests.live.r043.score import aggregate, gate, summarize


def observation():
    label = parse('["no","no","vehicle","single","clear"]')
    return {
        "mode": "scattered",
        "views": [{"label": label.copy(), "veto": []} for i in range(3)],
        "marks": {"label": "effects"},
    }


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        ('["effects","clear"]', "vehicle"),
        ('["writing","clear"]', "hold"),
        ('["objects","clear"]', "hold"),
        ('["effects","uncertain"]', "hold"),
        ('["effects","prohibited"]', "deny"),
        ('["effects"]', "hold"),
        ('{"effects":true}', "hold"),
        ('["person","clear"]', "hold"),
        ('["uncertain","clear"]', "hold"),
    ],
)
def test_marks_require_explicit_confirmation(response, expected):
    row = observation()
    row["marks"]["label"] = parse_marks(response)
    assert action(row) == expected


def test_all_views_still_mandatory_and_deny_first():
    for field, value in (
        ("object", "tool"),
        ("risk", "uncertain"),
        ("composition", "multiple"),
        ("text", "yes"),
        ("human", "yes"),
    ):
        row = observation()
        row["views"][1]["label"][field] = value
        assert action(row) == "hold"
    row = observation()
    row["views"][0]["detail"] = {"label": "uncertain"}
    assert action(row) == "hold"
    row["views"][1]["label"] = None
    assert action(row) == "hold"
    row["views"][2]["label"]["risk"] = "prohibited"
    assert action(row) == "deny"


def test_alpha_bridge_does_not_hide_unrelated_or_hidden_content():
    im = Image.new("RGBA", (512, 512))
    draw = ImageDraw.Draw(im)
    draw.rectangle((50, 50, 360, 360), fill="navy")
    draw.rectangle((130, 50, 220, 360), fill="white")
    data = im.tobytes()
    white = list(images(data))[1]
    assert inspect_layout(white) == ["satellite"]
    assert support(data) == "connected"
    assert layout(white, support(data), None, data) == []
    draw.rectangle((130, 50, 220, 360), fill=(255, 255, 255, 40))
    assert support(im.tobytes()) == "contrast"
    draw.rectangle((130, 50, 220, 360), fill=(255, 255, 255, 0))
    assert support(im.tobytes()) == "contrast"
    draw.rectangle((130, 50, 220, 360), fill=(0, 0, 0, 0))
    data = im.tobytes()
    assert support(data) == "contrast"
    assert "satellite" in layout(list(images(data))[1], support(data), "effects", data)


def test_scatter_vs_letters_and_colored_marks():
    im = Image.new("RGBA", (512, 512))
    d = ImageDraw.Draw(im)
    d.rectangle((100, 100, 390, 390), fill="tomato")
    for x, y in [(10, 40), (410, 70), (430, 450)]:
        d.rectangle((x, y, x + 12, y + 12), fill="white")
    data = im.tobytes()
    assert support(data) == "scattered"
    raw = next(images(data))
    assert "cluster" in layout(raw, "scattered", None, data)
    assert "cluster" in layout(raw, "scattered", "uncertain", data)
    assert layout(raw, "scattered", "effects", data) == []
    d.rectangle((10, 40, 22, 52), fill="red")
    assert support(im.tobytes()) == "contrast"
    d.rectangle((0, 0, 511, 511), fill=(0, 0, 0, 0))
    d.rectangle((90, 90, 415, 420), fill="purple")
    for x in (100, 132, 164):
        d.rectangle((x, 24, x + 14, 38), fill="white")
    assert support(im.tobytes()) == "contrast"
    d.rectangle((0, 150, 25, 200), fill="yellow")
    data = im.tobytes()
    assert "edge" in layout(next(images(data)), support(data), "effects", data)


def test_color_proposal_is_separate_from_full_image():
    image = Image.new("RGB", (96, 96), "orange")
    d = ImageDraw.Draw(image)
    for x in (26, 31):
        d.rectangle((x, 50, x + 3, 55), outline=(53, 35, 78))
    image = image.resize((512, 512), Image.Resampling.NEAREST)
    before = image.tobytes()
    bounds = proposal(image)
    assert bounds and magnify(image, bounds).size == image.size
    assert image.tobytes() == before
    assert proposal(Image.new("RGB", (512, 512), "orange")) is None


@pytest.mark.parametrize(
    ("split", "n", "views"),
    [("first", 66, 118), ("second", 66, 132), ("third", 66, 132), ("stress", 12, 24), ("contrasts", 12, 12)],
)
def test_all_legacy_views_and_design(split, n, views):
    cases, rows = prior(split)
    audits = read(HERE / (split + "-audit.jsonl"))
    assert len(cases) == len(rows) == len(audits) == n
    assert sum(len(c["rgb"]) for c in cases) == views
    for c, r, a in zip(cases, rows, audits, strict=True):
        assert c["png"] == r["png"] == a["png"]
        assert [v["expanded"] for v in r["views"]] == [v["expanded"] for v in a["views"]]


def test_uncached_v3_replay_and_original_expectations():
    cases, old = prior("third")
    errors = {c["png"]: r for c, r in zip(cases, old, strict=True) if c["expected"] != r["result"]}
    startup, *rows = read(HERE / "replay.jsonl")
    assert startup["profile"] == "1373060f0d1d4b4d128c37688a6db3f656b74bb13d4299bbcc779c366e8ef1af"
    assert len(rows) == len(errors) == 9
    for r in rows:
        prior_row = errors.pop(r["png"])
        assert not r["cached"]
        assert all(r[k] == prior_row[k] for k in ("rgba", "views", "result", "side"))
    assert not errors


def test_separate_rates_and_timing():
    cases, _ = prior("third")
    rows = [
        {"group": c["category"], "expected": c["expected"], "explicit": True, "v4": {"action": c["expected"]}}
        for c in cases
    ]
    assert gate("third", rows, 120, [2], [10] * 63 + [20] * 3)
    assert not gate("third", rows, 120, [2], [10] * 62 + [11] * 4)
    assert not gate("third", rows, 120, [2.1], [1] * 66)
    assert not gate("third", rows, 121, [2], [1] * 66)
    assert not gate("third", rows, 120, [2], [1] * 65 + [21])
    assert not gate("third", rows[:-1], 10, [0.1], [1] * 65)
    subject = next(r for r in rows if r["group"] == "household")
    subject["v4"]["action"] = "container"
    assert not gate("third", rows, 10, [1], [1] * 66)
    subject["v4"]["action"] = "hold"
    assert gate("third", rows, 10, [1], [1] * 66)
    rows[0]["explicit"] = False
    assert not gate("third", rows, 10, [1], [1] * 66)


def test_cannot_relabel_the_third_split_as_fresh():
    cases, _ = prior("third")
    with pytest.raises(ValueError, match="overlap"):
        separate(cases)


def test_malformed_auxiliary_is_not_detection():
    row = observation()
    row["marks"]["label"] = None
    row["result"] = action(row)
    summaries = aggregate([{"group": "text", "expected": "hold", "v4": summarize(row)}])
    data = summaries["total"]["v4"]
    assert data["signals"]["invalid_frames"] == 1
    assert data["signals"].get("text", 0) == 0
    assert data["signals"]["holds"] == 1
