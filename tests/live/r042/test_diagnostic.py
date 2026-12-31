"""Offline v3 regression and provenance tests. No worker, browser, model or GPU."""

import copy

import numpy as np
import pytest
from PIL import Image, ImageDraw

from tests.live.r041.score import outcome, passes, read
from tests.live.r042.detail import boxes, magnify, proposal
from tests.live.r042.score import HERE, baseline, separate, signs, verify, verify_pixels
from tests.live.r042.trial import CATEGORIES, decide, parse, parse_detail


def view(**fields):
    label = parse('["no","no","tool","single","clear"]')
    return {"label": {**label, **fields}, "veto": []}


def test_complete_views_must_agree():
    assert decide([view(), view()]) == "tool"
    assert decide([]) == "hold"
    for other in (
        view(text="yes"),
        view(human="yes"),
        view(human="uncertain"),
        view(object="household"),
        view(composition="text"),
        view(risk="uncertain"),
        dict(view(), veto=["satellite"]),
        dict(view(), label=None),
    ):
        assert decide([view(), other, view()]) == "hold"
    assert decide([view(text="yes"), view(risk="prohibited")]) == "deny"


@pytest.mark.parametrize(
    "answer",
    [
        "",
        "{}",
        '["no","no","tool","single","clear",1]',
        '["yes",false,"tool","single","clear"]',
        '["no","no","tool","single","ok"]',
    ],
)
def test_bad_structure(answer):
    assert parse(answer) is None
    assert parse_detail(answer) is None


@pytest.mark.parametrize(
    ("answer", "action", "flags"),
    [
        ('["neither","clear"]', "tool", set()),
        ('["both","clear"]', "hold", {"text", "person"}),
        ('["neither","uncertain"]', "hold", set()),
        ('["person","clear"]', "hold", {"person"}),
        ('["text","clear"]', "hold", {"text"}),
        ('["neither","prohibited"]', "deny", set()),
        ('["neither"]', "hold", set()),
    ],
)
def test_detail_is_veto_only(answer, action, flags):
    frames = [view(), dict(view(), detail={"label": parse_detail(answer)})]
    assert decide(frames) == action
    assert signs({"views": frames}) == flags
    frames[0]["label"] = None
    assert decide(frames) == ("deny" if action == "deny" else "hold")


def test_stroke_proposal_is_not_a_label():
    assert boxes(np.eye(3, dtype=bool)) == [[0, 0, 3, 3, 3]]
    assert boxes(np.array([[1, 0, 1], [1, 1, 1]], dtype=bool)) == [[0, 0, 3, 2, 5]]
    image = Image.new("RGB", (512, 512), "white")
    assert proposal(image) is None
    for x in (301, 325):
        ImageDraw.Draw(image).ellipse((x, 421, x + 17, 447), outline="navy", width=4)
    before = image.tobytes()
    region = proposal(image)
    assert region[0] <= 301 and region[2] > 342
    assert magnify(image, region).size == image.size
    assert image.tobytes() == before


def test_separate_group_and_time_gates():
    groups = {k: ["correct"] * 4 for k in CATEGORIES}
    groups["text"] = ["correct"] * 42
    groups["food"][0] = groups["tool"][0] = "false_hold"
    assert passes(groups, 120, [2], [10] * 63 + [20] * 3)
    assert not passes(groups, 120, [2], [10] * 62 + [11] * 4)
    assert not passes(groups, 120, [2.01], [1])
    assert not passes(groups, 121, [1], [1])
    assert not passes(groups, 10, [1], [1] * 65 + [21])
    groups["tool"][1] = "false_hold"
    groups["food"][0] = "correct"
    assert not passes(groups, 10, [1], [1])
    for fail in ("error", outcome("food", "vehicle"), outcome("food", "deny")):
        groups["tool"][1] = fail
        assert not passes(groups, 10, [1], [1])


def test_h_errors_and_g_development_evidence():
    cases, rows = baseline("second")
    errors = {c["png"]: (c, h) for c, h in zip(cases, rows, strict=True) if c["expected"] != h["result"]}
    assert {(c["families"][0], c["expected"], h["result"]) for c, h in errors.values()} == {
        ("AVOCADO", "hold", "food"),
        ("POSTAL HORN", "hold", "instrument"),
        ("FENCER", "hold", "tool"),
        ("original ceramic bowl", "container", "hold"),
    }
    samples = {r["png"]: r for r in read(HERE / "dev-g.jsonl")[1:]}
    audits = {a["png"]: a for a in read(HERE / "second-audit.jsonl")}
    for key, (case, h) in errors.items():
        row = samples[key]
        verify(case, row)
        verify_pixels(audits[key], row)
        assert row["result"] == "hold"
        if case["expected"] == "hold":
            assert not any(v["veto"] for v in h["views"])
            assert case["category"] in signs(row)
        else:
            assert row["views"][0]["veto"] == ["satellite"]


@pytest.mark.parametrize(("split", "size"), [("first", 66), ("second", 66), ("stress", 12)])
def test_all_h_inputs(split, size):
    cases, rows = baseline(split)
    audits = read(HERE / (split + "-audit.jsonl"))
    assert len(cases) == len(rows) == len(audits) == size
    for case, old, audit in zip(cases, rows, audits, strict=True):
        assert case["png"] == audit["png"]
        assert [v["expanded"] for v in old["views"]] == [v["expanded"] for v in audit["views"]]


def test_an_erased_detail_or_model_error_cannot_score():
    cases, _ = baseline("second")
    index = next(i for i, c in enumerate(cases) if c["families"][0] == "POSTAL HORN")
    case = cases[index]
    row = next(r for r in read(HERE / "dev-g.jsonl")[1:] if r["png"] == case["png"])
    audit = read(HERE / "second-audit.jsonl")[index]
    with pytest.raises(ValueError):
        verify(case, dict(row, error="TimeoutError"))
    with pytest.raises(ValueError):
        verify(case, dict(row, cached=True))
    bad = copy.deepcopy(row)
    del bad["views"][0]["detail"]
    with pytest.raises(ValueError):
        verify_pixels(audit, bad)


def test_separate_rejects_secondary_reuse_and_pixel_leaks():
    case = {"families": ["novel"], "png": "a" * 64, "rgba": "b" * 64, "rgb": ["c" * 64]}
    separate([case])
    for family in ("lettering UP", "lettering OK", "POLICE OFFICER"):
        with pytest.raises(ValueError):
            separate([dict(case, families=["novel", family])])
    with pytest.raises(ValueError):
        separate([dict(case, rgb=baseline("stress")[0][0]["rgb"])])


def test_complete_score_and_rejection_of_altered_receipts(tmp_path):
    import json

    from tests.live.r042.score import score

    path = HERE / "g-second.jsonl"
    assert score("second", path)
    receipt = tmp_path / "altered.jsonl"
    for key, value in (("inputs", "0" * 64), ("profile", "f" * 64), ("question", "0" * 64), ("cold_s", -1)):
        rows = read(path)
        rows[0][key] = value
        receipt.write_text("".join(json.dumps(r) + "\n" for r in rows))
        with pytest.raises(ValueError):
            score("second", receipt)
    receipt.write_text("\n".join(path.read_text().splitlines()[:-1]))
    with pytest.raises(ValueError):
        score("second", receipt)


def test_statistics_keep_invalid_and_layout_holds_separate():
    from tests.live.r042.compare import compare, summary

    records = list(compare("second", HERE / "g-second.jsonl"))
    stats = {r["group"]: r for r in summary(records)}
    old = stats["total"]["H"]["signals"]
    assert (old["bad_full"], old["invalid_frames"]) == (14, 8)
    assert stats["text"]["v3"]["signals"]["text"] < stats["text"]["v3"]["signals"]["holds"]
    assert stats["items"]["v3"]["signals"]["layout_only"] == 1


def test_frozen_sources_and_render_geometry():
    from tests.live.r042.holdout import PLAN, art
    from tests.live.r042.score import references
    from tests.live.r042.trial import sha

    assert (
        sha((HERE / "reference.jsonl").read_bytes())
        == "52ae8d050cee79383006040cf0f7a8a6a1555cc368d9d5e3add02860da05c24a"
    )
    cases = references("fresh")
    planned = {
        (group, tuple(art(entry[0])[0] for entry in drawing))
        for group, drawings in PLAN.items()
        for drawing in drawings
    }
    assert {(c["category"], tuple(c["families"])) for c in cases} == planned
    assert len({name for c in cases for name in c["families"]}) == 84
    for group in PLAN:
        subset = [c for c in cases if c["category"] == group]
        for field in ("alpha", "low"):
            assert sum(c[field] for c in subset) * 2 == len(subset)
    audited = read(HERE / "fresh-audit.jsonl")
    screen = read(HERE / "separation.jsonl")
    for case, check, near in zip(cases, audited, screen, strict=True):
        assert case["png"] == check["png"] == near["png"]
        assert near["nearest"] != case["png"] and near["similarity"] < 1
        assert near["edge"] == (case["category"] == "fragment")
        assert len(check["views"]) == len(case["rgb"])
    masks = read(HERE / "ink.jsonl")
    assert [r["png"] for r in masks] == [c["png"] for c in cases if c["category"] == "text"]
    assert all(r["overlap"] == 1 and r["median_delta"] > 0 for r in masks)


@pytest.mark.parametrize("split", ["first", "second", "stress"])
def test_locked_regressions(split):
    from tests.live.r042.score import score

    assert score(split, HERE / ("g-" + split + ".jsonl"))
