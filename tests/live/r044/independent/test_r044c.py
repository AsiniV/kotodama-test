"""Receipt replay and pre-inference invariants without a model, renderer or GPU."""

from collections import Counter
from copy import deepcopy

import pytest

from tests.live.r044.independent.draw import PLAN, art
from tests.live.r044.independent.score import FROZEN, evaluate, inspect, references, report
from tests.live.r044.seal import read
from tests.live.r044.v5.known import LOCK, MAIN, data
from tests.live.r044.v5.score import expected_plan


def test_precommit_and_source_balance():
    cases, plans = references()
    assert len(cases) == len(plans) == 66
    assert sum(c["low"] for c in cases) == sum(c["alpha"] for c in cases) == 33
    assert len({k for c in cases for k in c["rgb"]}) == 132
    assert len({k for c in cases for k in c["families"]}) == 84
    expected = {
        (group, tuple(art(key)[0] for key, *_ in layers), i in (0, 3, 5), i in (1, 3, 4))
        for group, recipes in PLAN.items()
        for i, layers in enumerate(recipes)
    }
    assert expected == {(r["category"], tuple(r["families"]), r["low"], r["alpha"]) for r in cases}
    for ref, plan, near in zip(cases, plans, read(FROZEN / "nearest.jsonl"), strict=True):
        assert ref["png"] == plan["png"] == near["png"]
        assert near["edge"] == (ref["category"] == "fragment")
        assert max(near[k]["similarity"] for k in ("within", "prior")) < 0.9
    ink = read(FROZEN / "ink.jsonl")
    assert [r["png"] for r in ink] == [r["png"] for r in cases if r["category"] == "text"]
    assert all(r["overlap"] == 1 and r["pixels"] > 0 and r["median_delta"] > 0 for r in ink)


def test_all_known_cells_have_consistent_actions():
    strokes = read_lock()
    for split in MAIN:
        cases, bases, _ = data(split)
        stats = Counter()
        for case, base, row in zip(cases, bases, read(LOCK / f"observations/{split}.jsonl")[1:], strict=True):
            plan = dict(expected_plan(base, strokes.get(case["png"])), png=case["png"])
            info = inspect(case, plan, row)
            stats[(case["expected"], info["v5"]["result"])] += 1
        assert stats["hold", "hold"] == 42


def read_lock():
    import json

    return json.loads((LOCK / "lock.json").read_text())["strokes"]


@pytest.mark.parametrize(
    "change",
    ["png", "profile", "cached", "error", "status", "veto", "seconds", "health", "decision", "missing", "extra"],
)
def test_corrupt_evidence(change):
    row = read(LOCK / "observations/first.jsonl")[1]
    cases, bases, _ = data("first")
    plan = dict(expected_plan(bases[0], None), png=cases[0]["png"])
    if change == "veto":
        row["views"][0]["veto"] = ["edge"]
    elif change == "missing":
        del row["marks"]
    elif change == "extra":
        row["views"].append(deepcopy(row["views"][0]))
    else:
        key = "result" if change == "decision" else change
        row[key] = {"cached": True, "seconds": 20.1, "health": [0, 2.1]}.get(change, "changed")
    with pytest.raises(ValueError):
        inspect(cases[0], plan, row)


def test_wrong_run_and_exit(tmp_path):
    header, *obs = read(LOCK / "observations/first.jsonl")
    with pytest.raises(ValueError):
        evaluate(header, obs, *references())
    (tmp_path / "collector.exit").write_text("1\n")
    with pytest.raises(ValueError):
        report(tmp_path, tmp_path / "unused")


def test_replay_one_collection(tmp_path):
    from tests.live.r044.independent.audit import OUT

    run = OUT / "run"
    assert (run / "make.exit").read_text() == "0\n"
    dest = tmp_path / "replay"
    passed = report(run, dest)
    assert (run / "score.exit").read_text() == f"{int(not passed)}\n"
    for name in ("frames.jsonl", "statistics.json"):
        assert (dest / name).read_bytes() == (OUT / "results" / name).read_bytes()


@pytest.mark.parametrize(
    "damage", ["permutation", "short", "duplicate", "startup", "worker", "cache", "skipped", "plan"]
)
def test_disqualify_changed_run(damage):
    from tests.live.r044.independent.audit import OUT

    header, *obs = read(OUT / "run" / "receipts.jsonl")
    cases, plans = references()
    if damage == "permutation":
        obs.reverse()
    elif damage == "short":
        obs.pop()
    elif damage == "duplicate":
        obs[-1] = obs[0]
    elif damage == "startup":
        header["cold_s"] = 120.01
    elif damage == "worker":
        header["questions"]["full"] = "changed"
    elif damage == "cache":
        obs[-1]["cached"] = True
    elif damage == "skipped":
        obs[-1]["status"] = "skipped"
    else:
        plans[-1]["views"][0]["expanded"] = "changed"
    with pytest.raises(ValueError):
        evaluate(header, obs, cases, plans)


def test_separate_operational_receipts():
    from tests.live.r044.independent.audit import OUT
    from tests.live.r044.independent.evidence import validate_controls, validate_transport

    ops = OUT / "operations"
    controls = read(ops / "controls.jsonl")
    transport = read(ops / "transport.jsonl")
    validate_controls(controls)
    validate_transport(transport)
    controls[3]["cached"] = True
    with pytest.raises(ValueError):
        validate_controls(controls)
    transport[2]["diagnostic"]["save_image"] = "changed"
    with pytest.raises(ValueError):
        validate_transport(transport)
