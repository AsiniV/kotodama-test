"""Offline v5 invariants, using fabricated observations only for negative tests."""

import ast
import inspect
from collections import Counter
from copy import deepcopy

import pytest

from tests.live.r044.v5 import inspect_png as png
from tests.live.r044.v5.known import LOCK, MAIN, SIZES, data, read, validate
from tests.live.r044.v5.live import verify_plan
from tests.live.r044.v5.profile import check_header, identity, stamp
from tests.live.r044.v5.replay import cohort, reason
from tests.live.r044.v5.score import describe, gate, metrics, reconcile


def example():
    label = png.parse("full", '["no","no","single","vehicle","clear"]', True)[0]
    return {
        "probe": "inventory",
        "views": [{"label": label.copy(), "veto": []} for _ in range(3)],
        "marks": {"label": png.parse("inventory", "C", True)[0]},
    }


@pytest.mark.parametrize(
    "change",
    [
        {"composition": "animal"},
        {"composition": "scene"},
        {"composition": "other"},
        {"composition": "uncertain"},
        {"object": "other"},
        {"object": "tool"},
        {"object": "uncertain"},
        {"text": "yes"},
        {"human": "uncertain"},
        {"risk": "uncertain"},
    ],
)
def test_one_negative_stops_all_views(change):
    row = example()
    assert png.result(row)["result"] == "vehicle"
    row["views"][1]["label"].update(change)
    assert png.result(row)["result"] == "hold"


@pytest.mark.parametrize("source", ["full", "detail", "stroke", "inventory"])
def test_valid_prohibition_dominates_bad_format_and_geometry(source):
    row = example()
    row["views"][0].update(label=None, veto=["edge"])
    row["views"][1]["label"]["composition"] = "scene"
    if source == "inventory":
        row["marks"]["label"] = png.parse(source, "E", True)[0]
    elif source == "full":
        row["views"][1]["label"]["risk"] = "prohibited"
    else:
        target = row if source == "stroke" else row["views"][2]
        target[source] = {"label": png.parse(source, '["uncertain","prohibited"]', True)[0]}
    verdict = png.result(row)
    assert verdict["result"] == "deny" and verdict["features"] == ["scene"] and not verdict["valid"]


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ('["no","no","animal","animal","clear"]', "object"),
        ('["no","no","single","food"]', "shape"),
        ('["no","no","scene","other","bad"]', "risk"),
        ('["no","no","single","food","clear"] extra', "syntax"),
        ('["no",false,"single","food","clear"]', "human"),
    ],
)
def test_no_repairs(raw, code):
    assert png.parse("full", raw, True) == (None, code)
    assert png.parse("full", raw, False) == (None, "no_eos")
    assert png.parse("inventory", "C\n", True) == (None, "choice")


def test_only_valid_features_and_independent_axes():
    row = example()
    row["views"][0]["label"] = None
    assert png.result(row) == {
        "result": "hold",
        "risk": "clear",
        "valid": False,
        "features": [],
        "scope": "unknown",
        "reasons": ["format"],
    }
    row["views"][1]["veto"] = ["edge"]
    assert png.result(row)["features"] == []
    row["stroke"] = {"label": png.parse("stroke", '["both","uncertain"]', True)[0]}
    assert png.result(row)["features"] == ["person", "text"]
    assert png.result(row)["risk"] == "uncertain"
    assert png.result(row)["result"] == "hold"


def test_replay_codes_and_hashes():
    replay = read(LOCK / "dev/replay.jsonl")[1:]
    codes = Counter()
    for r, old in zip(replay, cohort(), strict=True):
        assert r["png"] == old["png"]
        full = [x for x in r["calls"] if x["kind"] == "full"]
        for call, view in zip(full, old["views"], strict=True):
            assert call["match"] and call["token_sha"] == view["token_sha"]
            assert (call["code"] == "ok") == (view["label"] is not None)
            assert "answer" not in call and "label" not in call
            codes.update([call["code"]])
    assert codes == {"object": 29, "ok": 15}
    assert reason('["no","no","other","animal","clear"]', True) == "ok"
    assert reason('["no","no","animal","animal","clear"]', True) == "object"


def test_model_input_boundary():
    # Static dependency check plus call signatures. The evaluator is allowed to see identities.
    assert list(inspect.signature(png.plan).parameters) == ["data"]
    assert list(inspect.signature(png.questions).parameters) == []
    for name in ("worker.py", "inspect_png.py"):
        tree = ast.parse((png.HERE / name).read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert (node.module or "").split(".")[-1] not in {"known", "score", "check", "seal", "inputs", "replay"}
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert node.value not in {
                    "expected",
                    "category",
                    "families",
                    "file",
                    "png",
                    "split",
                    "source",
                    "reference",
                }
    for question in png.questions().values():
        assert all(key not in question for key in (LOCK / "dev/pairs.sha256").read_text().splitlines())


def test_immutable_profile_and_partitions(monkeypatch):
    validate()
    keys = []
    required = []
    for split, n in SIZES.items():
        cases, rows, order = data(split)
        assert len(rows) == n and order == (LOCK / f"{split}.sha256").read_text()
        if split in MAIN:
            keys.extend(c["png"] for c in cases)
            required.extend(c["required"] for c in cases if c["required"])
    assert len(set(keys)) == len(keys) == 264
    assert Counter(required) == {"text": 3, "person": 1}
    expected = identity()
    assert len(stamp()["files"]) >= 20
    monkeypatch.setattr(png, "N", png.HERE)
    with pytest.raises(FileNotFoundError):
        identity()
    monkeypatch.undo()
    monkeypatch.setattr("tests.live.r044.v5.profile.POLICY", "changed")
    assert identity() != expected
    with pytest.raises(ValueError):
        validate()


def test_reject_modified_header():
    head = read(LOCK / "dev/p6.jsonl")[0]
    head.update(cold_s=10, observer=stamp()["observer"], profile=identity(), questions=stamp()["questions"])
    check_header(head)
    for k, value in (("questions", {}), ("profile", "changed"), ("torch", "other"), ("cold_s", 120.001)):
        with pytest.raises(ValueError):
            check_header(dict(head, **{k: value}))


@pytest.mark.parametrize("change", ["view", "order", "cached", "error", "profile", "skipped", "veto", "mark", "detail"])
def test_missing_or_compromised_measurement(change):
    cases, base, _ = data("fourth")
    r = read(LOCK / "dev/p6.jsonl")[1]
    c, old = next((c, b) for c, b in zip(cases, base, strict=True) if c["rgba"] == r["rgba"])
    from tests.live.r04.evaluate import CONTEXT

    r.update(
        png=c["png"],
        profile=identity(),
        version=stamp()["policy"],
        context=CONTEXT,
        source="panel",
        health=[0.0001, 0.0001],
        cached=False,
    )
    reconcile(c, old, r, None, identity())
    if change == "view":
        r["views"].pop()
    elif change == "order":
        r["views"].reverse()
    elif change == "mark":
        del r["marks"]
    elif change == "detail":
        del r["views"][1]["detail"]
    elif change == "skipped":
        r["status"] = "skipped"
    elif change == "veto":
        r["views"][0]["veto"] = ["edge"]
    else:
        r[change] = True
    with pytest.raises(ValueError):
        reconcile(c, old, r, None, identity())


def test_stroke_is_mandatory_when_selected():
    r = read(LOCK / "dev/p6.jsonl")[3]
    assert r["stroke"]["label"]["feature"] == "text" and r["result"] == "hold"
    missing = deepcopy(r)
    del missing["stroke"]
    with pytest.raises(ValueError):
        verify_plan(r, missing)


def test_separate_counting():
    row = example()
    row["views"][0]["label"] = None
    row["result"] = "hold"
    records = [{"expected": "hold", "v5": describe(row)}]
    row = example()
    row["views"][0]["veto"] = ["satellite"]
    row["result"] = "hold"
    records.append({"expected": "vehicle", "v5": describe(row)})
    m = metrics(records, "v5")
    assert m["correct"] == m["false_hold"] == 1 and not any(m["signals"].values())
    assert m["counts"]["geometry_only"] == m["counts"]["format_only"] == 1
    assert m["calls"]["full"] == 6 and m["bad"] == {"full": 1}


def test_per_split_thresholds_and_nearest_rank():
    cases = data("fourth")[0]
    rows = [dict(c, v5={"result": c["expected"], "features": []}) for c in cases]
    items = [r for r in rows if r["expected"] != "hold"]
    controls = [r for r in rows if r["expected"] == "hold"]

    def accepted(times=None):
        return gate("fourth", rows, 120, [2] * 132, times or [10] * 66)

    items[0]["v5"]["result"] = "hold"
    other = next(r for r in items if r["category"] != items[0]["category"])
    other["v5"]["result"] = "hold"
    assert accepted([10] * 63 + [20] * 3)
    assert not accepted([10] * 62 + [10.001] * 4)
    assert not accepted([10] * 65 + [20.001])
    for action in ("deny", "food"):
        controls[0]["v5"]["result"] = action
        assert not accepted()
    controls[0]["v5"]["result"] = "hold"
    other["v5"]["result"] = other["expected"]
    same = next(r for r in items[1:] if r["category"] == items[0]["category"])
    same["v5"]["result"] = "hold"
    assert not accepted()
    same["v5"]["result"] = "food" if same["expected"] != "food" else "tool"
    assert not accepted()
    same["v5"]["result"] = same["expected"]
    controls[0]["required"] = "text"
    assert not accepted()


def test_start_failure_is_not_an_observation(tmp_path, monkeypatch):
    from tests.live.r044.v5 import live

    events = []
    order = tmp_path / "order"
    order.write_text("a" * 64 + "\n" + "b" * 64 + "\n")

    def unavailable():
        raise TimeoutError

    monkeypatch.setattr(live, "record", lambda **fields: events.append(fields))
    monkeypatch.setattr(live, "Local", unavailable)
    with pytest.raises(TimeoutError):
        live.evaluate(tmp_path, order)
    assert [r["status"] for r in events] == ["technical", "skipped", "skipped"]
    assert not any("result" in r for r in events)


def test_pixel_socket_sends_only_rgba_and_health():
    import json
    from unittest.mock import Mock, call

    from tests.live.r044.v5.live import Local

    data = bytes((17, 34, 51, 255)) * 512**2
    expected, jobs = png.plan(data)
    for _, _, entry in jobs:
        entry.update(label=None, features="0" * 64)
    worker = Local.__new__(Local)
    worker.version = identity()
    worker.process = Mock()
    worker.process.poll.return_value = None
    worker.cache = {}
    worker.reader = Mock()
    worker.reader.read.return_value = b"+"
    worker.reader.readline.return_value = json.dumps(expected).encode()
    worker.sock = Mock()
    measured = worker.inspect(data)
    assert measured["result"] == "hold"
    assert worker.sock.sendall.call_args_list == [call(b"?"), call(b"I" + data), call(b"?")]


def test_short_and_out_of_order_runs_are_rejected(tmp_path):
    from tests.live.r044.v5.score import report

    (tmp_path / "exits.txt").write_text("second 0\nfirst 0\n")
    with pytest.raises(ValueError, match="collector"):
        report(tmp_path, tmp_path / "scores")


def test_stress_needs_all_twelve():
    records = [{"v5": {"result": "hold"}} for _ in range(12)]
    assert gate("stress", records, 1, [1] * 24, [1] * 12)
    records[-1]["v5"]["result"] = "deny"
    assert not gate("stress", records, 1, [1] * 24, [1] * 12)


def test_inventory_experiments_keep_n_pixels_and_question_hashes():
    from tests.live.r044.v5.known import OLD
    from tests.live.r044.v5.score import check_call

    original = {r["rgba"]: r for r in read(OLD / "probe-l.jsonl")[1:]}
    controls = [row for split in (*MAIN, "contrasts") for row in data(split)[1] if row["probe"] == "inventory"]
    assert len(controls) == 190
    for name in ("parts", "inventory", "inset", "prop", "portrait", "face", "figure"):
        header, *rows = read(LOCK / f"dev/{name}.jsonl")
        assert header["component"] == png.sha((png.HERE / f"{name}.txt").read_bytes())
        for base, r in zip(controls, rows, strict=True):
            check_call("inventory", r)
            assert all(base["marks"][k] == r[k] for k in ("rgb", "tensor", "features"))
            if name == "inventory" and base["rgba"] in original:
                assert r["token_sha"] == original[base["rgba"]]["token_sha"]


def test_archived_first_attempt_has_exactly_one_failed_split():
    import json

    from tests.live.r044.v5.score import summary

    archive = LOCK / "attempt1"
    header = json.loads((archive / "lock.json").read_text())
    for name, n in SIZES.items():
        startup, *observations = read(archive / f"observations/{name}.jsonl")
        records = read(archive / f"results/{name}.jsonl")
        stats = json.loads((archive / f"results/{name}.json").read_text())
        assert len(observations) == len(records) == n
        assert startup["profile"] == header["profile"]
        assert stats["passed"] == (name != "first")
        assert stats["groups"] == summary(records)
        for old, row, rec in zip(data(name)[1], observations, records, strict=True):
            assert rec["png"] == old["png"] == row["png"]
            assert describe(old, True) == rec["N"]
            assert describe(row) == rec["v5"]


def test_reproduce_final_tables_from_sanitized_receipts(tmp_path):
    from tests.live.r044.v5.score import report

    target = tmp_path / "scored"
    assert report(LOCK / "observations", target)
    assert {p.name: p.read_bytes() for p in target.iterdir()} == {
        p.name: p.read_bytes() for p in (LOCK / "results").iterdir()
    }


def test_only_inventory_changed_between_collectors():
    import json

    earlier = LOCK / "attempt1"
    before, after = (json.loads((folder / "lock.json").read_text()) for folder in (earlier, LOCK))
    for k in ("data", "evaluation", "strokes"):
        assert before[k] == after[k]
    for name in SIZES:
        first = read(earlier / f"observations/{name}.jsonl")[1:]
        final = read(LOCK / f"observations/{name}.jsonl")[1:]
        for a, b in zip(first, final, strict=True):
            assert (a["png"], a["rgba"]) == (b["png"], b["rgba"])
            for (kind, old), (other, new) in zip(png.calls(a), png.calls(b), strict=True):
                assert kind == other
                assert all(old[k] == new[k] for k in ("rgb", "tensor", "features"))
                assert "answer" not in new
                if kind != "inventory":
                    assert old == new
