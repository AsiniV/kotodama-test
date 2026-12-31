"""Offline R04.4a invariants and historical observations. No GPU, renderer or model."""

import json
from collections import Counter

import numpy as np
import pytest
from PIL import Image, ImageDraw

from tests.live.r043.score import summarize
from tests.live.r044.check import FROZEN, baseline, replay, same_observation, validate_row
from tests.live.r044.loss import components
from tests.live.r044.score import distribution, location, report, table
from tests.live.r044.seal import HERE, OUT, SPLITS, lines, read
from tests.live.r044.strokes import restrict, ridges, select, window


def test_six_disagreements_are_pinned_to_original_evidence():
    old = baseline()
    rows = replay(old, OUT / "replay.jsonl")
    assert [r["result"] for r in rows] == ["hold", "hold", "food", "food", "hold", "vehicle"]
    assert [len(r["views"]) for r in rows] == [3, 1, 1, 1, 3, 3]
    assert [v["label"]["object"] for v in rows[0]["views"]] == ["container", "tool", "container"]
    assert rows[1]["views"][0]["detail"]["label"] == "uncertain"
    assert "detail" not in rows[2]["views"][0]
    assert rows[3]["views"][0]["detail"]["label"] == "neither"
    assert [v["label"]["object"] for v in rows[4]["views"]] == ["instrument", "instrument", "container"]
    assert all(v["label"]["object"] == "vehicle" for v in rows[5]["views"])
    assert all("text" not in summarize(r)["features"] for r in rows)


def test_order_features_and_policy_are_binding():
    a, b, *_ = read(OUT / "replay.jsonl")[1:]
    for replacement in (
        b,
        dict(a, cached=True),
        dict(a, version="other"),
        dict(a, views=a["views"][::-1]),
        dict(a, views=[dict(a["views"][0], features="a" * 64), *a["views"][1:]]),
    ):
        with pytest.raises(ValueError):
            same_observation(a, replacement)


def test_paired_overlays_match_both_rasters_and_transfer_is_separate():
    refs = read(FROZEN / "reference.jsonl")
    assert Counter(r["split"] for r in refs) == dict(zip(SPLITS, (66, 20, 24, 24), strict=True))
    for k in ("png", "rgba"):
        assert len({r[k] for r in refs}) == 134
    ink = read(HERE / "ink.jsonl")
    assert [{k: r[k] for k in ink[0]} for r in refs[:66] if r["category"] == "text"] == ink
    paired = refs[86:]
    assert {r["family"] for r in paired[:24]}.isdisjoint(r["family"] for r in paired[24:])
    for i in range(0, len(paired), 3):
        triple = paired[i : i + 3]
        assert [r["category"] for r in triple] == ["clean", "ornament", "text"]
        assert [r["expected"] for r in triple] == ["food", "food", "hold"]
        for k in ("family", "low", "alpha", "angle", "size", "split"):
            assert len({r[k] for r in triple}) == 1
        _, ornament, text = triple
        assert ornament["overlap"] == text["overlap"] == 1
        assert abs(ornament["median_delta"] / text["median_delta"] - 1) <= 0.15
    for i in range(0, len(paired), 6):
        coarse, dense = paired[i], paired[i + 3]
        assert coarse["low"] and not dense["low"]
        assert all(coarse[k] == dense[k] for k in ("angle", "size", "alpha", "family"))


def test_missing_wrong_partial_and_recognition_failure_are_distinct():
    cov = {r["png"]: r for r in read(OUT / "coverage.jsonl")}
    traces = read(OUT / "loss.jsonl")
    old = baseline()
    expected = [("absent", []), ("wrong", ["neither"] * 3), ("partial", ["uncertain"]), ("localized", ["neither"])]
    for trace, (region, labels) in zip(traces, expected, strict=True):
        k = trace["png"]
        record = cov[k]
        assert location([x for x in record["details"] if x is not None], trace["pixels"]) == region
        assert [v["detail"]["label"] for v in old[k]["views"] if "detail" in v] == labels
        assert "text" not in summarize(old[k])["features"]
    assert summarize(old[traces[1]["png"]])["bad_full"] == 3
    assert traces[0]["views"][0]["128"][0]["area"] == traces[0]["pixels"]
    assert location([89, 89], 100) == "partial"
    assert location([0, 90], 100) == "localized"


def test_layer_membership_uses_diagonal_contact_and_not_enclosing_bounds():
    mask = np.eye(6, dtype=bool)
    mask[0, 5] = True
    groups = components(mask, mask)
    assert sorted(g["ink"] for g in groups) == [1, 6]


@pytest.mark.parametrize("offset", [10, 30, 70])
def test_local_directional_cluster_moves_with_pixels(offset):
    grid = Image.new("RGBA", (96, 96), "white")
    pen = ImageDraw.Draw(grid)
    for t in (0, 4, 8):
        pen.rectangle((offset + t, offset + t // 2, offset + t + 2, offset + t // 2 + 5), outline="black")
    image = grid.resize((512, 512), Image.Resampling.NEAREST)
    original = image.tobytes()
    meta, crop = select(image)
    x, y, r, b = meta["bounds"]
    center = (offset + 5) * 512 / 96
    assert x < center < r and y < center < b
    assert 0 < meta["angle"] <= 55 and crop.size == image.size and crop.mode == "RGB"
    assert image.tobytes() == original


def test_no_edges_from_padding_or_one_sided_step():
    data = np.full((16, 16, 3), 200, dtype=np.int16)
    data[:, 8:] = 0
    assert ridges(data).max() == 0
    assert select(Image.new("RGBA", (512, 512), "white")) is None
    impulse = np.zeros((8, 8), bool)
    impulse[0, 0] = True
    assert window(impulse, 2).sum() == 9


@pytest.mark.parametrize("label", [None, "uncertain", "person", "text", "both", "neither", "prohibited"])
def test_extra_cannot_clear_a_veto_or_issue_an_item(label):
    extra = {"label": label}
    assert restrict("deny", extra) == "deny"
    assert restrict("hold", extra) == ("deny" if label == "prohibited" else "hold")
    assert restrict("food", extra) == {"neither": "food", "prohibited": "deny"}.get(label, "hold")
    assert restrict("hold", None) == "hold"


def test_nearest_rank_p95_is_not_interpolated():
    assert distribution([1] * 19 + [20])["p95"] == 1
    assert distribution([1] * 18 + [20])["p95"] == 20


def test_recorded_calls_and_deadlines_cannot_be_dropped_or_substituted():
    ref = read(FROZEN / "reference.jsonl")[0]
    audit = read(FROZEN / "audit.jsonl")[0]
    coverage = read(OUT / "coverage.jsonl")[0]
    row = read(OUT / "observations/fourth.jsonl")[1]
    validate_row(ref, audit, coverage, row)
    for malformed in (
        dict(row, extra=None),
        dict(row, extra=dict(row["extra"], rgb="a" * 64)),
        dict(row, extra=dict(row["extra"], answer="unexpected")),
        dict(row, seconds=row["base"]["seconds"]),
        dict(row, health=[0.1]),
        dict(row, result="food"),
        dict(row, base=dict(row["base"], cached=True)),
    ):
        with pytest.raises(ValueError):
            validate_row(ref, audit, coverage, malformed)


def test_offline_evidence_reproduces_comparison_and_separate_verdicts():
    frames, stats = report(OUT / "observations")
    assert stats["measurement_complete"] and not stats["recommend_addition"]
    assert lines(frames) == (OUT / "results/comparison.jsonl").read_text()
    assert table(frames) == (OUT / "results/frames.md").read_text()
    assert stats == json.loads((OUT / "results/statistics.json").read_text())
    for r in frames:
        assert r["N"]["action"] not in ("hold", "deny") or r["variant"]["action"] in ("hold", "deny")
        if r["extra"] in ("unused", "uncertain", None, "neither", "person"):
            assert r["variant"]["text"] == r["N"]["text"]
