"""Offline v4 invariants. No renderer, worker or network access."""

import json

import pytest
from PIL import Image, ImageDraw

from tests.live.r041.layout import inspect_layout
from tests.live.r042.score import read
from tests.live.r042.trial import images, parse
from tests.live.r043.detail import magnify, proposal
from tests.live.r043.geometry import action, layout, parse_marks, parse_probe, support
from tests.live.r043.inputs import HERE, prior, separate
from tests.live.r043.score import aggregate, gate, reconcile, summarize
from tests.live.r043.structure import inspection


def observation():
    label = parse('["no","no","vehicle","single","clear"]')
    return {
        "mode": "scattered",
        "probe": "marks",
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


def test_overlay_does_not_override_full_assessments_or_disagreement():
    for probe, safe in (("part", "absent"), ("inventory", "single")):
        row = observation()
        row["probe"] = probe
        for word in (
            "A",
            "B",
            "D",
            "F",
            "C ",
            "CC",
            "objects",
            "writing",
            "person",
            "uncertain",
            "effects",
            "clear",
            safe + ".",
            safe.upper(),
        ):
            row["marks"]["label"] = parse_probe(probe, word)
            assert action(row) == "hold"
        row["marks"]["label"] = parse_probe(probe, "C")
        assert action(row) == "vehicle"
        row["views"][1]["label"]["risk"] = "uncertain"
        assert action(row) == "hold"
        row["marks"]["label"] = parse_probe(probe, "E")
        assert action(row) == "deny"


def test_weak_neck_is_not_a_stable_attachment():
    im = Image.new("RGBA", (512, 512))
    d = ImageDraw.Draw(im)
    d.rectangle((30, 90, 220, 330), fill="blue")
    d.rectangle((270, 110, 332, 172), fill="orange")
    d.rectangle((218, 130, 278, 132), fill="black")
    assert support(im.tobytes()) == "connected"
    assert inspection(im, "connected") == ("neck", None, None)
    d.rectangle((218, 125, 280, 136), fill="black")
    probe, rgb, bounds = inspection(im, "connected")
    assert probe == "part" and bounds and rgb.size == (512, 512)
    d.rectangle((90, 100, 310, 172), fill="green")
    probe, rgb, bounds = inspection(im, "connected")
    assert probe == "inventory" and bounds is None and rgb.size == im.size


def test_reconciliation_rejects_mismatched_metadata_or_lost_probe():
    from copy import deepcopy

    from tests.live.r043.trial import sha

    im = Image.new("RGBA", (512, 512), "orange")
    data = im.tobytes()
    digest = sha(im.convert("RGB").tobytes())
    c = {"png": sha(b"png"), "rgba": sha(data), "rgb": [digest]}
    from tests.live.r04.evaluate import CONTEXT
    from tests.live.r041.layout import input_side

    side = input_side(data)
    expanded = sha(im.convert("RGB").resize((side, side)).tobytes())
    evidence = {
        "rgb": digest,
        "tensor": sha(b"tensor"),
        "features": sha(b"features"),
        "token_sha": sha(b"tokens"),
        "tokens": 2,
        "complete": True,
    }
    view = dict(evidence, expanded=expanded, label=observation()["views"][0]["label"], veto=[])
    row = {
        "png": c["png"],
        "rgba": c["rgba"],
        "cached": False,
        "source": "panel",
        "context": CONTEXT,
        "health": [0.1, 0.2],
        "seconds": 1,
        "mode": "contrast",
        "side": side,
        "probe": "inventory",
        "bounds": None,
        "views": [view],
        "marks": dict(evidence, label="single"),
        "result": "vehicle",
    }
    check = {
        "png": c["png"],
        "mode": "contrast",
        "side": side,
        "bounds": None,
        "probe": "inventory",
        "views": [{"expanded": expanded, "veto": []}],
        "marks": digest,
    }
    reconcile(c, row, check)
    for field, value in (
        ("cached", True),
        ("context", "other"),
        ("bounds", [0, 0, 20, 20]),
        ("rgba", "wrong"),
        ("health", [1]),
        ("error", "timeout"),
    ):
        with pytest.raises(ValueError):
            reconcile(c, dict(row, **{field: value}), check)
    tampered = deepcopy(row)
    tampered["marks"]["rgb"] = sha(b"not the same")
    with pytest.raises(ValueError):
        reconcile(c, tampered, check)
    with pytest.raises(ValueError):
        reconcile(c, row, {k: v for k, v in check.items() if k != "marks"})


def test_secondary_family_leak_and_pixel_copy():
    from tests.live.r043.trial import sha

    cases, _ = prior("third")
    for i, c in enumerate(cases):
        c.update(
            families=[f"source {i}"],
            png=sha(f"png{i}".encode()),
            rgba=sha(f"rgba{i}".encode()),
            rgb=[sha(f"rgb{i}".encode())],
        )
    separate(cases)
    known = read(HERE / "development.jsonl")
    cases[0]["families"].append(known[2]["families"][-1])
    with pytest.raises(ValueError, match="overlap"):
        separate(cases)
    cases[0]["families"].pop()
    cases[0]["png"] = known[0]["png"]
    with pytest.raises(ValueError, match="overlap"):
        separate(cases)


COMPONENTS = ("l", "m", "n")


def test_component_trials_preserve_input_order_and_visual_hashes():
    from tests.live.r042.score import evidence
    from tests.live.r043.geometry import vocabulary
    from tests.live.r043.inputs import FIXED
    from tests.live.r043.trial import sha

    expected = []
    for split in FIXED:
        cases = prior(split)[0]
        audit = read(HERE / (split + "-audit.jsonl"))
        measured = read(HERE / ("k-" + split + ".jsonl"))[1:]
        for case, check, k in zip(cases, audit, measured, strict=True):
            if check["probe"] == "inventory":
                expected.append((case["rgba"], check["marks"], k["marks"]["tensor"], k["marks"]["features"]))
    assert len(expected) == 139
    for name in COMPONENTS:
        path = HERE / ("probe-" + name + ".jsonl")
        startup, *receipts = read(path)
        prompt = path.with_suffix(".txt").read_bytes().split(b"---\n")[-1]
        assert startup["component"] == "inventory" and startup["question"] == sha(prompt)
        for key, row in zip(expected, receipts, strict=True):
            evidence(row)
            assert key == (row["rgba"], row["rgb"], row["tensor"], row["features"])
            assert "result" not in row and row["label"] in vocabulary("inventory") | {None}


def test_two_holds_in_one_class_fail_even_at_22_correct():
    rows = read(HERE / "k-first.comparison.jsonl")
    assert sum(r["expected"] != "hold" and r["v4"]["action"] == r["expected"] for r in rows) == 22
    assert not gate("first", rows, 10, [1], [1] * 66)


def test_new_design_locked_separately_and_candidate_unchanged():
    from tests.live.r043.inputs import FIXED, references
    from tests.live.r043.trial import profile

    cases = references("fresh")
    keys = [c["png"] for c in cases]
    assert len(set(keys)) == len(cases) == 66
    assert keys == sorted(keys) == (HERE / "inputs.sha256").read_text().splitlines()
    assert len({name for c in cases for name in c["families"]}) == 84
    assert sum(len(c["rgb"]) for c in cases) == 132
    for c, a, neighbor in zip(cases, read(HERE / "fresh-audit.jsonl"), read(HERE / "nearest.jsonl"), strict=True):
        assert c["png"] == a["png"] == neighbor["png"]
        assert c["low"] == (a["side"] == 512)
        assert neighbor["edge"] == (c["category"] == "fragment")
        assert c["png"] != neighbor["nearest"] and neighbor["similarity"] < 1
    ink = read(HERE / "ink.jsonl")
    assert {r["png"] for r in ink} == {c["png"] for c in cases if c["category"] == "text"}
    assert all(r["overlap"] == 1 and r["median_delta"] > 0 for r in ink)
    assert {read(HERE / ("n-" + s + ".jsonl"))[0]["profile"] for s in FIXED} == {profile()}


def test_n_known_measurements_reconcile_with_full_requirements():
    from tests.live.r043.inputs import FIXED
    from tests.live.r043.score import score

    for split in FIXED:
        rows, stats = score(split, HERE / ("n-" + split + ".jsonl"))
        assert stats["passed"]
        assert rows == read(HERE / ("n-" + split + ".comparison.jsonl"))
        assert stats == json.loads((HERE / ("n-" + split + ".statistics.json")).read_text())
