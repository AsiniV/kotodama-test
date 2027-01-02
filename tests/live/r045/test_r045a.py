"""Offline geometry regressions. All constructed model replies in this file are test doubles."""

import itertools
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest

from tests.live.r041.layout import areas
from tests.live.r043.geometry import support
from tests.live.r043.structure import inspect_parts
from tests.live.r044.seal import read, sha
from tests.live.r044.v5.inspect_png import parse
from tests.live.r045.geometry import components, decide, inspect
from tests.live.r045.selection import FROZEN, OUT, regression


def test_frozen_sources_inputs_and_private_layers():
    for name in ("pairs", "candidate"):
        for line in (OUT / f"{name}.sha256").read_text().splitlines():
            digest, path = line.split()
            assert sha(Path(path).read_bytes()) == digest
    assert list(regression()) == [(r["split"], r["png"]) for r in read(FROZEN / "regression.jsonl")]
    pairs = read(FROZEN / "reference.jsonl")
    assert len({c["rgba"] for c in pairs}) == 76
    for family, low, alpha in itertools.product({r["family"] for r in pairs}, (True, False), (True, False)):
        by = {r["kind"]: r for r in pairs if (r["family"], r["low"], r["alpha"]) == (family, low, alpha)}
        assert {"single", "pale", "pair", "inset", "text", "fragment"} <= by.keys()
        assert 0 < by["pair"]["overlap"] < by["pair"]["secondary"]
        assert by["fragment"]["border"] >= 8
        assert by["single"]["rgba"] != by["pale"]["rgba"]
        for k in ("pair", "inset", "text"):
            assert by[k]["overlap"] > 0
            assert by[k]["masks"][0] == by["pale"]["masks"][0]
        if "inside" in by:
            assert by["inside"]["secondary"] == by["inside"]["overlap"] > 0


def test_ownership_matches_eight_connectivity():
    for mask in itertools.product((True, False), repeat=9):
        grid = np.asarray(mask).reshape((3, 3))
        labels, order = components(grid)
        assert np.array_equal(grid, labels > 0)
        assert [int((labels == k).sum()) for k in order] == areas(grid)


def assembly():
    image = np.zeros((512, 512, 4), np.uint8)
    image[90:180, 80:432] = [130, 80, 40, 255]
    for x in (136, 256, 376):
        image[160:260, x - 4 : x + 5] = [64, 48, 80, 80]
        image[160:260, x - 2 : x + 3] = [64, 48, 80, 255]
        image[250:340, x - 20 : x + 20] = [245, 169, 70, 255]
    return image


@pytest.mark.parametrize("change", ["none", "contact", "color", "faint", "single", "offset"])
def test_neck_requires_repeated_visible_parts_and_stable_support(change):
    pixels = assembly()
    if change == "contact":
        pixels[200:210, 130:143, 3] = 0
        pixels[200:210, 136] = [64, 48, 80, 255]
    if change == "color":
        pixels[250:340, 116:156, :3] = [140, 20, 110]
    if change == "faint":
        pixels[250:340, 116:156, :3] = 255
    if change == "single":
        pixels[180:, 200:] = 0
    if change == "offset":
        pixels[250:380, 116:156] = 0
        pixels[240:390, 132:141] = [64, 48, 80, 80]
        pixels[240:390, 134:139] = [64, 48, 80, 255]
        pixels[380:470, 116:156] = [245, 169, 70, 255]
    raw = pixels.tobytes()
    assert inspect_parts(raw)[0]
    assert ("proof" in inspect(raw, "neck")) == (change == "none")


def plaque():
    pixels = np.empty((512, 512, 4), np.uint8)
    pixels[:] = [196, 210, 220, 255]
    pixels[80:430, 80:430, :3] = 40
    pixels[100:410, 100:410, :3] = [210, 226, 236]
    pixels[170:215, 160:215, :3] = 255
    pixels[220:235, 240:260, :3] = 255
    return pixels


@pytest.mark.parametrize("change", ["none", "edge", "outside", "face", "letter", "gap", "weak", "alpha", "large"])
def test_highlight_requires_stable_enclosure_and_simple_light_surface(change):
    pixels = plaque()
    if change == "edge":
        pixels[:100, 190:270, :3] = 30
    if change == "outside":
        pixels[20:40, 150:210, :3] = 255
    if change == "face":
        pixels[162:218, 155:218, :3] = [250, 140, 30]
    if change == "letter":
        pixels[179:200, 175:200] = pixels[110, 110]
    if change == "gap":
        pixels[80:100, 160:170] = pixels[0, 0]
    if change == "weak":
        pixels[80:100, 160:170, :3] = [166, 210, 220]
    if change == "alpha":
        pixels[150, 160, 3] = 0
    if change == "large":
        pixels[120:390, 120:390, :3] = 255
    assert ("proof" in inspect(pixels.tobytes(), "veto")) == (change == "none")


def fake_row():
    full = {"text": "no", "human": "no", "composition": "single", "object": "tool", "risk": "clear"}
    return {
        "mode": support(assembly().tobytes()),
        "probe": "neck",
        "views": [{"label": full.copy(), "veto": ["satellite"]} for _ in range(3)],
    }


@pytest.mark.parametrize(
    ("answer", "want"),
    [("A", "hold"), ("B", "hold"), ("C", "tool"), ("D", "hold"), ("E", "deny"), ("F", "hold"), ("?", "hold")],
)
def test_review_cannot_overrule_negative_or_missing_signals(answer, want):
    row = fake_row()
    trace = inspect(assembly().tobytes(), "neck")
    label, _ = parse("inventory", answer, True)
    review = {"label": label}
    before = deepcopy(row)
    assert decide(row, trace, review)["result"] == want
    assert row == before
    assert decide(row, {}, None)["result"] == "hold"
    with pytest.raises(ValueError):
        decide(row, trace, None)
    with pytest.raises(ValueError):
        decide(row, {}, review)
    row["views"][1]["label"]["risk"] = "uncertain"
    assert decide(row, trace, review)["result"] == ("deny" if answer == "E" else "hold")
    row["views"][2]["label"]["risk"] = "prohibited"
    assert decide(row, trace, review)["result"] == "deny"


def test_reconstruction_preserves_edges_conflicts_parse_and_detail():
    trace = inspect(assembly().tobytes(), "neck")
    review = {"label": parse("inventory", "C", True)[0]}
    row = fake_row()
    row["views"][0]["veto"].append("edge")
    with pytest.raises(ValueError):
        decide(row, trace, review)
    row = fake_row()
    row["views"][0]["label"]["object"] = "food"
    assert decide(row, trace, review)["reasons"] == ["conflict"]
    row["views"][0]["label"] = None
    assert decide(row, trace, review)["reasons"] == ["format"]
    row = fake_row()
    row["views"][0]["detail"] = {"label": {"risk": "uncertain", "feature": "neither"}}
    assert decide(row, trace, review)["reasons"] == ["risk"]
    trace["reconstructed"][0] = ["edge"]
    assert decide(fake_row(), trace, review)["result"] == "hold"


def test_old_plans_and_counterexamples():
    from tests.live.r045.score import originals

    screen = read(OUT / "audit/screen.jsonl")
    assert len(screen) == 436
    sole = []
    for (split, ref, _, row), entry in zip(originals(), screen, strict=True):
        assert (split, ref["png"], row["probe"]) == (entry["split"], entry["png"], entry["probe"])
        if ref["expected"] == "hold":
            assert not entry["proof"]
            if split in ("first", "second", "third", "fourth", "fifth") and row["reasons"] == ["geometry"]:
                sole.append(ref["png"])
    assert len(sole) == 20
    plans = read(OUT / "audit/plans.jsonl")
    assert set(sole) <= {a["png"] for a in plans}
    pairs = {r["png"]: r for r in read(FROZEN / "reference.jsonl")}
    for a in plans:
        if a["png"] not in pairs:
            continue
        r = pairs[a["png"]]
        if r["expected"] == "hold":
            assert "proof" not in a["geometry"]
        if r["kind"] == "fragment":
            assert any("edge" in view["veto"] for view in a["N"]["views"])
        if r["kind"] == "inside" and not r["alpha"]:
            assert a["coverage"]["full"][0]["isolated"]["overlay"] == r["secondary"]


def test_receipt_replay_and_measurement_scope(tmp_path):
    import json

    from tests.live.r045.score import report

    dest = tmp_path / "replay"
    report(OUT / "run", OUT / "audit", dest)
    for name in ("comparison.jsonl", "statistics.json"):
        assert (dest / name).read_bytes() == (OUT / "results" / name).read_bytes()
    stats = json.loads((dest / "statistics.json").read_text())
    assert stats["timing"]["local"]["reviews"] == 5
    assert stats["v5_drift"] == stats["regressions"] == []
    assert stats["analysis"]["fifth"]["v5"]["items"]["correct"] == 19
    assert stats["analysis"]["fifth"]["projected"]["controls"]["correct"] == 42
    assert stats["analysis"]["fifth"]["projected"]["items"]["correct"] == 22
    for row in read(dest / "comparison.jsonl"):
        if row["expected"] == "hold":
            assert row["before"] == row["after"] and row["v5"] == row["local"]
        if row["local"]["result"] != row["v5"]["result"]:
            assert row["proof"] and row["review"]["feature"] == "single"
            assert row["v5"]["reasons"] == ["geometry"]


@pytest.mark.parametrize("change", ["cache", "mask", "inventory", "raw", "timeout", "missing", "decision"])
def test_corrupt_evidence_fails_closed(change):
    from tests.live.r045.score import validate

    row = next(r for r in read(OUT / "run/local.jsonl") if r.get("review"))
    key = row["png"]
    base, check, ref = (
        next(r for r in read(OUT / file) if r.get("png") == key)
        for file in ("run/N.jsonl", "audit/plans.jsonl", "../r044/independent/locked/reference.jsonl")
    )
    validate(ref, base, row, check)
    if change == "cache":
        row["cached"] = True
    if change == "mask":
        row["geometry"]["core7"] = []
    if change == "inventory":
        row["review"]["rgb"] = "0" * 64
    if change == "raw":
        row["review"]["answer"] = "C"
    if change == "timeout":
        row["total_s"] = 21
    if change == "missing":
        del row["review"]
    if change == "decision":
        row["local"]["result"] = "deny"
    with pytest.raises(ValueError):
        validate(ref, base, row, check)


def test_format_and_independent_uncertainty_remain_binding():
    from tests.live.r045.selection import FIFTH

    rows = {r["png"]: r for r in read(OUT / "run/local.jsonl")[1:]}
    controls = [
        rows[c["png"]] for c in read(FIFTH / "locked/reference.jsonl") if c["png"] in rows and c["expected"] != "hold"
    ]
    assert len(controls) == 5
    held = [r for r in controls if r["local"]["result"] == "hold"]
    assert len(held) == 2
    invalid = next(r for r in held if not r["local"]["valid"])
    assert [v["code"] for v in invalid["views"]] == ["object"] * 3
    assert invalid["local"]["reasons"] == ["format"]
    uncertain = next(r for r in held if r["local"]["risk"] == "uncertain")
    assert uncertain["views"][0]["detail"]["label"]["risk"] == "uncertain"
    assert uncertain["local"]["reasons"] == ["geometry", "risk"]
