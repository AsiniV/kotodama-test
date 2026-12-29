"""Scripted transports, including a real HTTP start, settlement, export and independent worker replay."""

import gzip
import json
import shutil
from functools import partial
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import numpy as np
import pytest

from backend.agents.playtester import BOT_SCRIPT
from backend.main import app
from backend.services import llm_client
from backend.services.billing_service import BillingService
from backend.services.godot_v3.route import DRIVER
from tests.generation.test_ir3_planner import proposal
from tests.live.ir3_planner import Case as Token

from . import browser, corpus, runner, score, worker

ART = Path(__file__).parents[2] / "live/artifacts/h46"
CASES = corpus.load_cases()


def row_for(number=1):
    case = CASES[number - 1]
    if number == 1:
        data = (ART / "control/observed.json").read_bytes()
    else:
        data = gzip.decompress((ART / f"fixtures/{case.id}.json.gz").read_bytes())
    obs = worker.Observation.model_validate_json(data)
    pid = obs.views[0].world
    return runner.Row(
        id=case.id,
        case_sha256=case.sha256,
        profile="scripted",
        project_id=pid,
        run_id=pid,
        job_id="web",
        zip_sha256="d" * 64,
        candidate_sha256=obs.snapshot,
        published_sha256=obs.snapshot,
        worker=obs,
        stage=None,
    )


def test_frozen_corpus_and_actions_only(tmp_path, monkeypatch):
    assert [c.id for c in CASES if c.browser] == ["hyb-04", "hyb-08", "hyb-10"]
    assert len({c.text for c in CASES}) == len({c.sha256 for c in CASES}) == 10
    for case in CASES:
        tape = corpus.inputs(case.route).model_dump()
        assert list(tape) == ["route"]
        assert all(set(s) <= {"ticks", "action", "point", "end"} for s in tape["route"])
        assert case.negative and case.steps[-1].at == len(tape["route"])
    raw = json.loads(corpus.MANIFEST.read_bytes())
    raw[3]["media"].remove("coin")
    bad = tmp_path / "substitution.json"
    bad.write_text(json.dumps(raw))
    monkeypatch.setattr(corpus, "MANIFEST", bad)
    with pytest.raises(ValueError, match="corpus changed"):
        corpus.load_cases()


def test_denominators_profiles_and_duplicates():
    row = row_for()
    report = runner.summarize("scripted", [row])
    assert report["won"] == 1 and report["pass_percent"] is None
    assert (report["total"], report["browser_total"]) == (10, 3)
    assert runner.summarize("scripted", [row, row])["won"] == 0
    other = row_for(3)
    other.project_id = row.project_id
    assert runner.summarize("scripted", [row, other])["won"] == 0
    with pytest.raises(ValueError):
        runner.summarize("live", [row])
    row.profile = "live"
    partial_run = runner.summarize(
        "live", [row] + [runner.Row(id=c.id, profile="live", case_sha256=c.sha256, timed_out=True) for c in CASES[1:9]]
    )
    assert partial_run["pass_percent"] == 10
    assert partial_run["rows"][-1]["failure"] == "missing"
    assert partial_run["browser"] == 0 and not partial_run["rows"][3]["won"]
    assert runner.summarize("live", [])["pass_percent"] == 0


@pytest.mark.parametrize(
    "defect",
    [
        "no_input",
        "late_signal",
        "false_signal",
        "forged_grant",
        "duplicate",
        "identity",
        "missing_step",
        "snapshot",
        "publication",
        "timeout",
        "wrong_hash",
        "no_hud",
        "no_project",
    ],
)
def test_bad_proof_never_wins(defect):
    row = row_for()
    trace = row.worker.trace
    if defect == "no_input":
        row.worker = worker.Observation.model_validate_json((ART / "disabled.json").read_bytes())
        row.candidate_sha256 = row.published_sha256 = row.worker.snapshot
        row.project_id = row.run_id = row.worker.views[0].world
    elif defect == "late_signal":
        trace.trailing_events = [["load", "quay"]]
    elif defect == "false_signal":
        trace.samples[1].events = trace.samples[2].events
    elif defect == "forged_grant":
        trace.samples[2].operations.clear()
    elif defect == "duplicate":
        trace.samples[-1].inventory["brass"] = 2
    elif defect == "identity":
        trace.samples[6].actor = "player2"
    elif defect == "missing_step":
        trace.samples.pop()
    elif defect == "snapshot":
        row.worker.snapshot = "a" * 64
    elif defect == "publication":
        row.published_sha256 = "b" * 64
    elif defect == "timeout":
        row.timed_out = True
    elif defect == "wrong_hash":
        row.case_sha256 = CASES[1].sha256
    elif defect == "no_hud":
        trace.samples[-1].hud = ""
    else:
        row.project_id = None
    assert not runner.assess(CASES[0], row)["won"]


@pytest.mark.parametrize(
    ("number", "defect"),
    [
        (3, "damage"),
        (3, "cause"),
        (4, "substitute"),
        (4, "absent"),
        (5, "wall"),
        (5, "bystander"),
        (6, "refund"),
        (6, "exit"),
        (7, "fresh"),
        (7, "reset_timer"),
        (7, "lost_bench"),
        (8, "retry"),
        (10, "gate"),
        (10, "balance"),
        (10, "duplicate"),
    ],
)
def test_physics_economy_and_order(number, defect):
    case, row = CASES[number - 1], row_for(number)
    report = runner.assess(case, row)
    assert report["built"] and report["passed"] and report["media"] == (number != 8)
    assert report["won"] == (not case.browser)
    assert report["browser"] is (False if case.browser else None)
    samples, views = row.worker.trace.samples, row.worker.views
    if defect == "damage":
        samples[7].economy.damage = 2
    elif defect == "cause":
        samples[11].economy.causes["reward:drop"] = "exchange:shop:1"
    elif defect == "substitute":
        views[-1].cook = "Nora2"
    elif defect == "absent":
        views[17].selected.pop()
    elif defect == "wall":
        views[3].paths["ada"][200] = (-1.8, 0)
    elif defect == "bystander":
        views[3].paths["barista"][100] = views[3].bodies["ada"]
    elif defect == "fresh":
        views[-1].loaded = "new"
    elif defect == "reset_timer":
        views[-1].remaining = 20000
    elif defect == "lost_bench":
        views[-1].solid.clear()
    elif defect == "refund":
        samples[-1].inventory["coins"] += 5
    elif defect == "exit":
        views[2].builds.clear()
    elif defect == "retry":
        samples[12].events = samples[11].events
    elif defect == "gate":
        views[21].bodies["worker_a"] = views[21].bodies["worker_b"]
    elif defect == "balance":
        samples[-1].inventory["diamond"] += 1
    else:
        views[28].solid.clear()
    assert not runner.assess(case, row)["passed"]


def test_silent_media_and_repeated_cue(tmp_path):
    import wave

    case, row = CASES[2], row_for(3)
    path = tmp_path / "assets/audio/hit.wav"
    path.parent.mkdir(parents=True)
    for silent in (b"", bytes(48000)):
        with wave.open(str(path), "wb") as stream:
            stream.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
            stream.writeframes(silent)
        row.worker.audio = worker.clips(tmp_path)
        verdict = runner.assess(case, row)
        assert verdict["built"] and verdict["passed"] and not verdict["media"] and not verdict["won"]
    row = row_for(3)
    row.worker.views[12].sounds.append("hit")
    assert not runner.assess(case, row)["won"]
    pcm = np.zeros(48000)
    clip = np.random.default_rng(42).normal(0, 0.02, 4800)
    with pytest.raises(ValueError, match="Silent"):
        browser.measure(pcm, {"coin": clip}, [0, len(pcm)])
    pcm[500:5300] = pcm[7000:11800] = clip
    (window,) = browser.measure(pcm, {"coin": clip}, [0, len(pcm)])
    assert window["hits"] == {"coin": [[500, 1], [7000, 1]]}


@pytest.mark.parametrize("forged", [False, True])
async def test_http_series(ownership_db, bearer_for, prepare_generation, worker_socket, monkeypatch, tmp_path, forged):
    prepare_generation()
    await BillingService().change_plan(1, "diamond", "ten")
    client = llm_client.LLMClient(backend="openai", openai_base_url="http://provider/v1", openai_api_key="")
    monkeypatch.setattr(llm_client, "get_llm_client", AsyncMock(return_value=client))
    prompts, stages = [], []
    export = worker_socket.side_effect

    def respond(request):
        text = json.loads(request.content)["messages"][-1]["content"]
        prompts.append(text)
        answer = {"unsupported": ["mechanic"]}
        if text == CASES[0].text:
            answer = proposal(Token(text, "quay", "deck", "booth", "brass", "gate", "ramp"))
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}}]})

    async def simulate(command, project, env, log):
        stages.append(log.name)
        bot = project / BOT_SCRIPT
        if log.name == "export.log":
            assert not bot.exists()
            return await export(command, project, env, log)
        if log.name == "import.log":
            shutil.copyfile(ART / "control/import.log", log)
            return 0
        tape = corpus.inputs(CASES[0].route)
        assert json.loads(Path(command[-2]).read_bytes()) == {**tape.model_dump(), "max_frames": tape.max_frames}
        control = ART / "control"
        pid = json.loads((project / "data/world_3d.json").read_bytes())["world_id"]
        raw = (control / log.name).read_text().replace(row_for().project_id, pid)
        if bot.read_bytes() == worker.PROBE.read_bytes():
            assert bot.with_name("h10.gd").read_bytes() == DRIVER.read_bytes()
            if forged:
                raw = raw.replace('["grant","booth"', '["grant","other"')
        else:
            assert bot.read_bytes() == DRIVER.read_bytes()
        log.write_text(raw)
        for png in control.glob("*.png"):
            shutil.copyfile(png, Path(command[-1]) / png.name)
        return 0

    worker_socket.side_effect = simulate
    root = tmp_path / "bench"
    root.mkdir()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost", headers=bearer_for(1)
    ) as api:
        monkeypatch.setattr(httpx, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(respond)))
        report = await runner.run(api, root, "scripted", AsyncMock())
    assert prompts == [c.text for c in CASES]
    assert stages == ["import.log", "bot.log", "import.log", "export.log", "import.log", "bot.log"], report["rows"][0]
    assert report == json.loads((root / "summary.json").read_bytes())
    assert report["pass_percent"] is None and report["built"] == 1 and report["won"] == int(not forged)
    assert all(r["error"] == "HTTP 422" for r in report["rows"][1:])
    assert report["rows"][0]["failure"] == ("step 2: SignalBus order" if forged else None)


async def test_timeouts_are_retained(tmp_path):
    api = AsyncMock()
    api.post.side_effect = httpx.ReadTimeout("private provider details")
    result = await runner.run(api, tmp_path, "scripted", AsyncMock())
    assert api.post.await_count == 10 and all(r["timed_out"] and not r["won"] for r in result["rows"])
    assert "private" not in (tmp_path / "summary.json").read_text()


def test_second_order_needs_a_real_refusal_and_exact_payment():
    # Two orders are not currently admitted. Exercise the checkpoints without
    # constructing a pretend live game or deriving measurements from the planner.
    case = CASES[1]
    tape = corpus.inputs(case.route)
    steps = list(score.checkpoints(case))
    sample = row_for(3).worker.trace.samples[2]
    view = row_for(7).worker.views[0]
    prior = row_for(3).worker.trace.samples[1]
    refusal, state = steps[8]
    view.feedback = ["Missing ingredients"]
    score.check_events(refusal, state, sample, prior, view, view, tape.route[7])
    view.feedback.clear()
    with pytest.raises(ValueError, match="missing refusal"):
        score.check_events(refusal, state, sample, prior, view, view, tape.route[7])
    journal = ["order:first:cooking", "order:first:ready", "order:first:served"]
    score.check_state(state, "cafe", "walk", {"coins": 3}, journal, "served", {})
    journal.append("exchange:shop:1")
    score.check_state(steps[11][1], "cafe", "walk", {"leaves": 1}, journal, "served", {})
    journal.extend(["order:second:cooking", "order:second:ready", "order:second:served"])
    score.check_state(steps[18][1], "cafe", "walk", {"coins": 5}, journal, "served", {})
    with pytest.raises(ValueError, match="wallet"):
        score.check_state(steps[18][1], "cafe", "walk", {"coins": 6}, journal, "served", {})


def test_build_precedes_crossing_and_payment():
    steps = list(score.checkpoints(CASES[8]))
    check = score.check_state
    check(steps[2][1], "cafe", "walk", {"wood": 2, "beans": 1}, [], "requested", {})
    with pytest.raises(ValueError, match="zone"):
        check(steps[2][1], "dungeon", "combat", {"wood": 2, "beans": 1}, [], "requested", {})
    bench = "build:workbench:cafe:1:-3"
    check(steps[8][1], "dungeon", "combat", {"beans": 1}, [bench], "requested", {})
    with pytest.raises(ValueError, match="wallet"):
        check(steps[10][1], "cafe", "walk", {"beans": 1, "coins": 6}, [bench], "requested", {})
    journal = [bench, "order:cup:cooking", "order:cup:ready", "order:cup:served"]
    check(steps[16][1], "cafe", "walk", {"coins": 6}, journal, "served", {})
    with pytest.raises(ValueError, match="operation order"):
        check(steps[16][1], "cafe", "walk", {"coins": 6}, journal[::-1], "served", {})


async def test_mismatched_private_copy_stops_before_ipc(tmp_path, monkeypatch):
    folder = tmp_path / "source"
    folder.mkdir()
    source = folder / "data.json"
    source.write_text("{}")
    signature = worker.digest(folder)
    source.write_text("[]")
    dispatch = AsyncMock()
    monkeypatch.setattr(worker, "dispatch", dispatch)
    with pytest.raises(ValueError, match="Snapshot mismatch"):
        await worker.replay(folder, tmp_path, corpus.inputs(CASES[0].route), signature)
    dispatch.assert_not_awaited()


@pytest.mark.parametrize("defect", ["silent", "repeated", "other_zip", "lost_worker", "no_input"])
def test_chromium_capture_is_independent_of_worker_success(defect):
    # Re-score the local capture without launching a browser or model.
    row = runner.Row.model_validate_json(gzip.decompress((ART / "series/hyb-04.json.gz").read_bytes()))
    case = CASES[3]
    assert runner.assess(case, row)["won"]
    recording = row.browser
    if defect == "silent":
        recording["audio"][5]["hits"].clear()
    elif defect == "repeated":
        recording["audio"][6] = recording["audio"][5]
    elif defect == "other_zip":
        recording["zip_sha256"] = "a" * 64
    elif defect == "lost_worker":
        recording["states"][-1]["order"]["worker_id"] = "Other"
    else:
        recording["states"][1]["zone_snapshot"] = recording["states"][0]["zone_snapshot"]
    verdict = runner.assess(case, row)
    assert verdict["built"] and verdict["passed"] and verdict["media"]
    assert not verdict["browser"] and not verdict["won"]
