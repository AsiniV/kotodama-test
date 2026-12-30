"""Re-score the recorded candidate offline. A passing test confirms the evidence, not live acceptance."""

import gzip
import json
import re
import wave
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from backend.schemas.agent_schemas import GamePlan3D
from backend.services.godot_v3 import round_trip
from backend.services.godot_v3.route import Trace
from backend.services.ir3_planner import assemble_game_ir_v3, is_web_plan
from tests.generation import ir3_web_budget as budget
from tests.generation import test_auto_web_export as web
from tests.generation.ir3_benchmark import corpus, runner, score, worker
from tests.generation.ir3_novel_inputs import corpus as novel
from tests.generation.ir3_novel_inputs import runner as novelty
from tests.generation.prompt_benchmark import score as adventure
from tests.generation.prompt_benchmark.test_hybrid_baseline import DRIVER, SOURCES
from tests.live import ir3_save

from . import audit

ART = Path(__file__).parents[2] / "live/artifacts/h48"
CANDIDATE = "87e0463ac74603721c7e854bc11997e08537d974"
RERUN = ART / "rerun"
RERUN_BASE = "b3f6561e2c3671060f01aa3b890a07af66337b5b"
api = web.api


def read(path):
    return json.loads(path.read_bytes())


def rows_for(batch):
    data = gzip.decompress((ART / batch / "rows.jsonl.gz").read_bytes())
    return [runner.Row.model_validate_json(line) for line in data.splitlines()]


@pytest.mark.parametrize("batch", ["a", "b"])
def test_h46_attempts_including_refusals_and_missing_media(batch):
    rows = rows_for(batch)
    report = runner.summarize("live", rows)
    assert report == read(ART / batch / "summary.json")
    assert report["corpus"] == corpus.CORPUS_SHA256
    assert [r["id"] for r in report["rows"] if r["browser"] is not None] == list(corpus.BROWSER)
    receipt = read(ART / batch / "audit.json")
    audit.check_attempts(corpus.load_cases(), rows, receipt)
    assert all(f["zip_bytes"] <= budget.PROFILE["limits"]["zip_bytes"] for f in receipt["downloads"].values())
    # A browser pass cannot replace missing clips. A plan alone earns no credit.
    assert report["rows"][7]["failure"] == "media" and report["rows"][7]["browser"]
    assert all(not r["built"] and not r["won"] for r in report["rows"] if r["error"] == "PlanOnly")
    assert report["pass_percent"] == 100 * report["won"] / 10
    assert (report["built"], report["passed"], report["media"], report["won"], report["browser"]) == (4, 4, 3, 3, 3)


@pytest.mark.parametrize("batch", ["a", "b"])
def test_h46_release_gate(batch):
    root = RERUN / batch
    rows = rows_for("rerun/" + batch)
    report = runner.summarize("live", rows)
    assert report == read(root / "summary.json")
    assert [report[k] for k in ("built", "passed", "media", "won", "browser")] == [10, 10, 10, 10, 3]
    receipt = read(root / "audit.json")
    cases = corpus.load_cases()
    audit.check_attempts(cases, rows, receipt)
    assert audit.starts(root / "observations.log", cases) == receipt["posts"]
    assert len(receipt["ledger"]["charges"]) == len(receipt["downloads"]) == 10
    assert max(f["zip_bytes"] for f in receipt["downloads"].values()) <= budget.PROFILE["limits"]["zip_bytes"]

    # H10 runs before export. The H46 scorer above uses a separate copy of the release.
    proofs = json.loads(gzip.decompress((root / "h10.json.gz").read_bytes()))
    for row in rows:
        proof = proofs[row.id]
        plan = GamePlan3D.model_validate(proof["plan"])
        trace = Trace.model_validate_json(json.dumps(proof["trace"]))
        assert proof["project_id"] == row.project_id and is_web_plan(plan)
        assert assemble_game_ir_v3(plan)
        round_trip.verify(plan, trace)
        if row.id == "hyb-08":
            assert plan.player_clips
            trace.samples[11].advanced.clear()
            with pytest.raises(ValueError, match="playback"):
                round_trip.verify(plan, trace)
    assert rows[6].worker.views[-1].loaded == "loaded"
    assert rows[6].worker.trace.samples[-1].inventory == {"coins": 4, "leaves": 0}


@pytest.mark.parametrize(
    ("case", "error"),
    [
        ("hyb-02", "service state"),
        ("hyb-05", "formation arrival"),
        ("hyb-07", "service state"),
        ("hyb-09", "physical contact"),
    ],
)
def test_incomplete_prepublication_proof(case, error):
    proof = json.loads(gzip.decompress((RERUN / "a/h10.json.gz").read_bytes()))[case]
    plan = GamePlan3D.model_validate(proof["plan"])
    trace = Trace.model_validate_json(json.dumps(proof["trace"]))
    if case == "hyb-02":  # a failed second order must leave the wallet intact
        trace.samples[8].inventory["coins"] -= 1
    elif case == "hyb-05":
        trace.samples[-1].formation.bodies.clear()
    elif case == "hyb-07":
        trace.samples[-1].operations.pop()
    elif case == "hyb-09":
        trace.samples[4].areas.remove("hatch")
    with pytest.raises(ValueError, match=error):
        round_trip.verify(plan, trace)


def test_worker_controls():
    case = corpus.load_cases()[0]
    for name in ("control", "disabled"):
        observation = worker.Observation.model_validate_json(gzip.decompress((RERUN / f"{name}.json.gz").read_bytes()))
        pid = observation.views[0].world
        if name == "disabled":
            with pytest.raises(ValueError, match="movement"):
                score.verify(case, observation, pid)
        else:
            score.verify(case, observation, pid)
            assert score.media(case, observation)


def test_distinct_series_and_releases():
    receipts = []
    for root in (ART, RERUN):
        assert read(root / "a/hashes.json") == read(root / "b/hashes.json")
        receipts.extend(read(root / batch / "audit.json") for batch in ("a", "b", "flat"))
    # H10 also records formation and clip playback. H46 prompts, probe and scoring are unchanged.
    before, after = (read(root / "a/hashes.json") for root in (ART, RERUN))
    before.pop("route.gd")
    after.pop("route.gd")
    assert before == after
    jobs = [job for receipt in receipts for job in receipt["ledger"]["jobs"]]
    for key in ("run_id", "job_id"):
        assert len({job[key] for job in jobs}) == len(jobs)
    hashes = [item["zip_sha256"] for receipt in receipts for item in receipt["downloads"].values()]
    assert len(set(hashes)) == len(hashes)


@pytest.mark.parametrize(("archive", "revision"), [(ART, CANDIDATE), (RERUN, RERUN_BASE)])
def test_phase41_uses_its_own_scorer_and_candidate(archive, revision):
    folder = archive / "flat"
    records = [json.loads(line) for line in (folder / "results.jsonl").read_bytes().splitlines()]
    rows = [adventure.Row.model_validate(record) for record in records]
    cases = adventure.load_cases()
    assert adventure.summarize("live", rows) == read(folder / "summary.json")
    for case, row, saved in zip(cases, rows, records, strict=True):
        assert row.versions["runner_git"] == revision
        assert row.versions["corpus"] == SOURCES[adventure.MANIFEST]
        assert row.versions["driver"] == SOURCES[DRIVER]
        assert adventure.assess(case, row) == saved
        assert saved["passed"] and saved["goal_passed"] and saved["missing_slots"] == []
    receipt = read(folder / "audit.json")
    audit.check_attempts(cases, rows, receipt)
    assert audit.starts(folder / "observations.log", cases) == receipt["posts"]


@pytest.mark.parametrize("sample", ["adv-01", "adv-04", "adv-10"])
@pytest.mark.parametrize("archive", [ART, RERUN])
def test_phase41_browser_recordings(sample, archive):
    root = archive / "flat"
    rows = [adventure.Row.model_validate_json(line) for line in (root / "results.jsonl").read_bytes().splitlines()]
    row, = (r for r in rows if r.id == sample)
    folder = root / sample
    log = (folder / "chromium.log").read_text()
    assert f"{sample} {row.web_sha256}" in log and f"Chromium {budget.PROFILE['chromium']}" in log
    if sample == "adv-04":
        assert log.count("down e ") == 2 and "down a " in log and "down w " in log
        strike = budget.sha((folder / "sfx_action_0.wav").read_bytes())
        assert strike in (folder / "soundcheck.log").read_text()
        assert strike in (root / "media.log").read_text()
        far, near = (float(value) for value in re.findall(
            r"max residual NCC .*: ([.0-9]+)", (folder / "soundcheck.log").read_text()
        ))
        assert far < 0.5 <= near
    else:
        assert "down d " in log and "up d " in log
        assert "walk[" in log and "idle[" in log
    total, matched = re.search(r"bgm_main_theme.ogg non-silent windows (\d+) NCC >= 0.50 (\d+)", log).groups()
    assert int(total) > 0 and matched == total
    for name in ("before.png", "during.png", "after.png", "browser.wav"):
        path = folder / name
        assert f"{budget.sha(path.read_bytes())} {sample}/{name}" in log
    with wave.open(str(folder / "browser.wav"), "rb") as wav:
        assert wav.getframerate() == 16000 and wav.getnchannels() == 1
        assert wav.getnframes() > 0 and any(wav.readframes(wav.getnframes()))


@pytest.mark.parametrize("archive", [ART, RERUN])
def test_budgets_and_reload_on_both_packages(archive):
    root = archive / "budget"
    report = read(root / "report.json")
    assert report["profile"] == budget.PROFILE
    for name in budget.SCENES:
        scene = report["scenes"][name]
        for cache in budget.CACHES:
            traces = [json.loads(gzip.decompress((root / name / f"{cache}-{i}.json.gz").read_bytes()))
                      for i in range(budget.PROFILE["warmups"] + budget.PROFILE["measurements"])]
            result = budget.score(scene["package"], cache, traces)
            assert result == scene[cache]
            assert not result["failures"]


@pytest.mark.parametrize("archive", [ART, RERUN])
def test_stress_fixture_is_separate_from_the_paid_start(archive):
    root = archive / "budget"
    ledger = read(root / "ledger.json")
    scenes = read(root / "report.json")["scenes"]
    base, dense = (scenes[name]["package"] for name in budget.SCENES)
    job, = ledger["jobs"]
    charge, = ledger["charges"]
    assert job["status"] == "completed" and not job["leased"] and not ledger["reservations"]
    assert job["run_id"] == charge["ref_id"] == base["project_id"] and job["job_id"] == base["job_id"]
    assert charge["token_type"] == "generation" and charge["delta"] == -1
    models = read(root / "models.json")
    assert models["project_id"] == dense["project_id"] != base["project_id"]
    assert sorted(len(b["bindings"]) for b in models["bundles"]) == [1, 3, 18]
    assert len({b["cache_key"] for b in models["bundles"]}) == 3


@pytest.mark.parametrize("archive", [ART, RERUN])
def test_separate_save_probe(archive):
    ir3_save.check_trace(read(archive / "save/trace.json"))
    line, = (s for s in (archive / "save/bot.log").read_text().splitlines() if s.startswith("H19 "))
    legacy = json.loads(line[4:])
    assert legacy["loaded"] and legacy["unchanged"] and legacy["valid"] and legacy["version"] == 2


@pytest.mark.parametrize(("batch", "wins"), [("first", 2), ("regression", 5)])
def test_h47_archives_stay_outside_both_tens(batch, wins):
    folder = ART.parent / "h47" / batch
    report = read(folder / "summary.json")
    cases, refusal = novel.load()
    rows = [runner.Row.model_validate_json(gzip.decompress((folder / f"{c.id}.json.gz").read_bytes())) for c in cases]
    result = novelty.summarize("live", rows)
    assert result["price_pair_verified"] and result["won"] == report["won"] == wins
    assert report["pins"] == novel.PINS and report["series"] == batch
    for row in report["rows"]:
        assert row.pop("cost")["generation_debits"] == int(row["built"])
    assert result["rows"] == report["rows"]
    negative = report["negative"]
    assert negative["passed"] and negative["cost"]["generation_debits"] == 0
    assert negative["status"] == refusal["status"] and negative["code"] == refusal["code"]


async def test_settlement_after_regular_prompt_and_rejected_evidence(api, prepare_generation, tmp_path):
    case = adventure.load_cases()[0]
    prepare_generation(AsyncMock(return_value=web.PASS), from_prompt=True)
    response = await api.post(web.GEN + "/start-prompt", json={"text_description": case.text})
    start = response.raise_for_status().json()
    release = (await web.status(api, start["project_id"]))["web_export"]
    row = adventure.Row(id=case.id, profile="scripted", versions={}, report="report.json",
                        project_id=start["project_id"], run_id=start["run_id"], job_id=release["job_id"])
    bundle = await api.get(f"{web.GEN}/{row.project_id}/download?format=web")
    data = bundle.raise_for_status().content
    row.web_sha256 = budget.sha(data)
    folder = tmp_path / case.id
    folder.mkdir()
    (folder / "web.zip").write_bytes(data)
    ledger = audit.read_ledger(tmp_path / "ownership.db")
    audit.reconcile([case], [row], ledger)
    assert audit.verify_files(tmp_path, tmp_path / "workspaces", row)["zip_bytes"] == len(data)
    (folder / "web.zip").write_bytes(data[:-1])
    with pytest.raises(ValueError, match="download hash"):
        audit.verify_files(tmp_path, tmp_path / "workspaces", row)
    assert not adventure.assess(case, row)["passed"]
    ledger["charges"] *= 2
    with pytest.raises(ValueError, match="debits"):
        audit.reconcile([case], [row], ledger)


@pytest.mark.parametrize("defect", ["reservation", "stale release", "claim", "wrong prompt"])
def test_inconsistent_settlement_is_not_evidence(defect):
    ledger = read(ART / "a/audit.json")["ledger"]
    job = ledger["jobs"][0]
    if defect == "reservation":
        ledger["reservations"] = 1
    elif defect == "claim":
        job["leased"] = 1
    elif defect == "wrong prompt":
        job["prompt_sha256"] = "0" * 64
    else:
        job["job_id"] = ledger["jobs"][1]["job_id"]
    with pytest.raises(ValueError, match=defect):
        audit.reconcile(corpus.load_cases(), rows_for("a"), ledger)


def test_duplicate_post_even_after_refusal(tmp_path):
    log = tmp_path / "live.log"
    line = 'HTTP Request: POST http://localhost/api/v1/generation/start-prompt "HTTP/1.1 502 Bad Gateway"\n'
    log.write_text(line * 2 + "hyb-01 start-prompt HTTP 502\n")
    with pytest.raises(ValueError, match="repeated POST"):
        audit.starts(log, corpus.load_cases()[:1])


@pytest.mark.parametrize("field", ["zip_sha256", "pcm_sha256"])
def test_swapped_browser_proof(field):
    receipt = read(ART / "a/audit.json")
    files = receipt["downloads"]
    files["hyb-04"][field] = files["hyb-10"][field]
    with pytest.raises(ValueError, match="hash"):
        audit.check_attempts(corpus.load_cases(), rows_for("a"), receipt)
