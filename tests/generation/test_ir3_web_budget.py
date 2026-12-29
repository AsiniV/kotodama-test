"""H44. Exercise both owner downloads offline, then replay fixed browser observations."""

import gzip
import json
import shutil
from functools import partial
from pathlib import Path
from unittest.mock import AsyncMock
from zipfile import ZipFile

import httpx
import pytest

from backend.main import app
from backend.services import blender_protocol, godot_protocol, godot_v3, llm_client
from backend.services.billing_service import BillingService
from backend.services.web_build import web_entry
from tests.generation import ir3_web_budget as budget
from tests.generation import ir3_web_budget_live as live
from tests.generation import test_ir3_hybrid_loop as h27

ART = h27.EVIDENCE.parent / "h44"


async def test_owner_downloads(ownership_db, bearer_for, prepare_generation, worker_socket, monkeypatch, tmp_path):
    prepare_generation()
    await BillingService().change_plan(1, "premium", "signup")
    client = llm_client.LLMClient(backend="openai", openai_base_url="http://provider/v1", openai_api_key="")
    monkeypatch.setattr(llm_client, "get_llm_client", AsyncMock(return_value=client))
    prompts = []

    def respond(request):
        prompts.append(json.loads(request.content)["messages"][-1]["content"])
        reply = json.dumps({"unsupported": [], "hybrid_loop": h27.terms(budget.CASE).model_dump()})
        return httpx.Response(200, json={"choices": [{"message": {"content": reply}}]})

    version = "Blender 4.5.18 LTS"

    async def box(recipe, *, timeout):
        name = "hero" if recipe.dimensions_m.y == 1.8 else "oak"
        data = (budget.FIXTURES / f"geometry/{name}.glb").read_bytes()
        return {
            "status": "ok", "version": version, "export": blender_protocol.EXPORT_SETTINGS,
            "sha256": budget.sha(data),
        }, data

    monkeypatch.setattr(godot_v3, "blender_version", AsyncMock(return_value=version))
    monkeypatch.setattr(godot_v3, "render_box", AsyncMock(side_effect=box))
    export = worker_socket.side_effect
    releases = []

    async def simulate(command, project, env, log):
        if log.name == "export.log":
            assert "--export-release" in command
            assert not (project / "scripts/bot_player").exists()
            scene = (project / godot_v3.MAIN_SCENE).read_text()
            assert "ModeMusic" in scene and "FeedbackComponent" in scene
            releases.append((len(list(project.rglob("*.glb"))), scene.count("clips = ExtResource")))
            return await export(command, project, env, log)
        recorded = h27.EVIDENCE / "lighthouse/worker"
        shutil.copyfile(recorded / log.name, log)
        if log.name == "bot.log":
            for frame in recorded.glob("*.png"):
                shutil.copyfile(frame, Path(command[-1]) / frame.name)
        return 0

    worker_socket.side_effect = simulate
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost", headers=bearer_for(1)
    ) as api:
        with monkeypatch.context() as patch:
            patch.setattr(httpx, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(respond)))
            _, packages = await live.generate(api, ownership_db, tmp_path)
    assert prompts == [budget.CASE["text"]] * 5
    assert releases == [(0, 0), (3, 4)]
    for package, files in packages.values():
        pid = package["project_id"]
        html = web_entry(pid, 1, package["job_id"])
        archive = tmp_path / f"{pid}.zip"
        assert package["zip_bytes"] == archive.stat().st_size
        assert package["zip_sha256"] == budget.sha(archive.read_bytes())
        assert files[html.with_suffix(".pck").name] == b"GDPC"
        # A same-size JS substitution must not pass a name/length-only comparison.
        script = html.with_suffix(".js")
        script.write_bytes(b"x" * len(files[script.name]))
        with pytest.raises(ValueError, match="ZIP mismatch"):
            budget.archive_files(archive.read_bytes(), html)
        script.write_bytes(files[script.name])
        with ZipFile(archive, "a") as out:
            out.writestr("../injected.js", b"untrusted")
        with pytest.raises(ValueError, match="ZIP members"):
            budget.archive_files(archive.read_bytes(), html)


def test_budget_decision_from_h27():
    assert budget.sha((budget.FIXTURES / "web_budget_v3.json").read_bytes()) == (
        "46118a5db03e46cd8dbeb89f84e4c859f97725dea784f6d9670590910c6f5ef0"
    )
    for case in h27.CASES:
        folder = h27.EVIDENCE / case["name"]
        trace = json.loads((folder / "trace.json").read_bytes())
        gaps = budget.distribution(json.loads((folder / "intervals.json").read_bytes()))
        assert trace["chromium"] == budget.PROFILE["chromium"]
        assert gaps["median"] == 50 and gaps["p95"] == pytest.approx(66.67, abs=0.01)
        assert gaps["max"] <= 116.665 < budget.PROFILE["limits"]["transition_ms"]
        assert trace["first_control_ms"] <= 2978.3 < budget.PROFILE["limits"]["first_control_ms"]
        assert trace["zip_bytes"] <= 8340115 < budget.PROFILE["limits"]["zip_bytes"]


def test_recorded_profile_and_worker_limits():
    report = json.loads((ART / "report.json").read_bytes())
    assert report["profile"] == budget.PROFILE and report["webgl"] == "enabled"
    assert list(report["scenes"]) == list(budget.SCENES)
    host = report["host"]
    assert host["max_bytes"] == godot_protocol.MAX_BYTES
    assert host["max_files"] == godot_protocol.MAX_FILES
    assert host["max_seconds"] == godot_protocol.MAX_SECONDS
    assert host["tmpfs_bytes"] == 1536 * 1024**2
    for name, pids in (("worker", 256), ("blender", 128)):
        worker = host[name]
        assert worker["cpu.max"] == "200000 100000" and worker["memory.swap.max"] == "0"
        assert 0 < int(worker["memory.peak"]) <= int(worker["memory.max"]) == 2 * 1024**3
        assert 0 < int(worker["pids.peak"]) <= int(worker["pids.max"]) == pids
    generation = report["generation"]
    assert generation["godot"].startswith("4.3.") and "llvmpipe" in generation["worker_renderer"]
    assert generation["planner_summary_s"] == budget.distribution(generation["planner_s"])
    assert len(generation["planner_s"]) == 3 and generation["planner_warmup_s"] > 0
    assert generation["prompt_to_ready_s"] > 0
    assert generation["dense_assembly_s"] > 0 and generation["dense_export_s"] > 0


def observations(name="lighthouse", cache="cold"):
    scene = json.loads((ART / "report.json").read_bytes())["scenes"][name]
    runs = [json.loads(gzip.decompress((ART / name / f"{cache}-{i}.json.gz").read_bytes())) for i in range(4)]
    return scene, runs


@pytest.mark.parametrize("name,visible", [("lighthouse", 12), ("dense", 30)])
@pytest.mark.parametrize("cache", budget.CACHES)
def test_recorded_series(name, visible, cache):
    scene, runs = observations(name, cache)
    for trace in runs:
        assert trace["renderer"] == scene["renderer"]
        assert len(trace["changes"]) == 8
    result = budget.score(scene["package"], cache, runs)
    assert result == scene[cache] and not result["failures"]
    assert all(r["visible_rts"] == visible for r in result["runs"])


@pytest.mark.parametrize("fault", ["gpu", "missing", "no_draws", "cache", "unit", "zip", "size", "transition"])
def test_reject_incomplete_evidence(fault):
    scene, runs = observations()
    t = runs[-1]
    if fault == "gpu":
        t["renderer"]["gpu"] = "SwiftShader"
    elif fault == "missing":
        runs.pop()
    elif fault == "no_draws":
        t["frames"][50][1] = 0
    elif fault == "cache":
        t["transfer"][t["project_id"] + "_web.wasm"][0] = 0
    elif fault == "unit":
        t["samples"]["move_to_gate"]["positions"]["worker_b"] = [0, 0, 0]
    elif fault == "zip":
        t["zip_sha256"] = "0" * 64
    elif fault == "size":
        t["renderer"]["pixels"] = [960, 540]
    else:
        t["changes"].pop()
    with pytest.raises((AssertionError, ValueError)):
        budget.score(scene["package"], "cold", runs)


def test_one_slow_run_survives_pooling_and_warmup_is_excluded():
    scene, runs = observations()
    runs[0]["first_control_ms"] = 9000
    # Deliberately slow a single measured run, including one isolated stall.
    last = runs[-1]
    last["first_control_ms"] = 3501
    stall = last["changes"][0]["start"]
    for i, frame in enumerate(last["frames"]):
        frame[0] = 34_000 * i + (200_000 if i >= stall else 0)
    package = dict(scene["package"], zip_bytes=10485761)
    result = budget.score(package, "cold", runs)
    assert result["first_control_ms"]["max"] == 3501
    assert [f["run"] for f in result["failures"] if f["metric"] == "zip_bytes"] == [1, 2, 3]
    assert {f["metric"]: f["value"] for f in result["failures"] if f["run"] == 3} == {
        "first_control_ms": 3501, "zip_bytes": 10485761, "frame_p95_ms": 34, "transition_ms": 234,
    }
