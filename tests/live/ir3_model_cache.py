"""Opt-in real Blender exports and isolated Godot imports for the exact same 20-chair IR."""

import asyncio
import hashlib
import json
import math
import os
import shutil
import time
from pathlib import Path

import pytest

from backend.core import paths
from backend.core.config import get_settings
from backend.services import godot_v3
from backend.services.godot_dispatch import copy_project, dispatch
from tests.fixtures.chairs_v3 import chairs
from tests.live import ir3_blender_worker

worker = ir3_blender_worker.worker


async def observe(project, folder, ir):
    snapshot = folder / "input"
    output = folder / "output"
    copy_project(project, snapshot)
    observer = snapshot / "scripts/bot_player/bot_player.gd"
    observer.parent.mkdir()
    shutil.copyfile(Path(__file__).with_suffix(".gd"), observer)
    response = await dispatch(snapshot, output, timeout=60, kind="playtest", scenario={"max_frames": 1})
    logs = "\n".join((output / name).read_text() for name in ("import.log", "bot.log"))
    assert response["status"] == "ok" and response["version"].startswith("4.3.") and "ERROR:" not in logs, logs
    result, = (json.loads(line[4:]) for line in logs.splitlines() if line.startswith("H32 "))
    assert result["zone"] == "hall" and result["scenes"] == ["res://models/seat00/model.glb"]
    assert result["seat_meshes"] == 1 and result["instances"] == len(result["transforms"]) == 20
    assert result["changed"] == ["chair00"]
    for entity in ir.entities:
        sample = result["transforms"][entity.entity_id]
        p = entity.transform.position
        yaw = math.radians(entity.transform.rotation_degrees.y)
        assert sample["position"] == pytest.approx([p.x, p.y, p.z], abs=1e-5)
        assert sample["axis_z"] == pytest.approx([math.sin(yaw), 0, math.cos(yaw)], abs=1e-5)
        assert sample["parts"] == 6 and sample["solid"]
    return dict(result, godot=response["version"])


@pytest.mark.skipif(
    not Path(get_settings().godot_worker_socket).is_socket(),
    reason="Set GODOT_WORKER_SOCKET to a running isolated Godot 4.3 worker with Xvfb",
)
async def test_real_cold_and_warm_builds(worker, tmp_path, monkeypatch):
    ir = chairs()
    payload = ir.model_dump_json()
    jobs = []
    render = godot_v3.render_box

    async def record(*args, **kwargs):
        report, data = await render(*args, **kwargs)
        jobs.append(report["job_id"])
        return report, data

    monkeypatch.setattr(godot_v3, "render_box", record)
    measurements = {"input_sha256": hashlib.sha256(payload.encode()).hexdigest()}
    projects = {}
    for run in ("cold", "warm"):
        previous = len(jobs)
        start = time.perf_counter_ns()
        project = await godot_v3.build_model_candidate("hall", ir, workspace_path=tmp_path)
        elapsed = (time.perf_counter_ns() - start) / 1e6
        assert ir.model_dump_json() == payload
        glb, = project.rglob("*.glb")
        report = json.loads(glb.with_name("report.json").read_bytes())
        assert report["cache_hit"] == (run == "warm")
        assert jobs[previous:] == ([report["job_id"]] if run == "cold" else [])
        projects[run] = project
        measurements[run] = {"build_ms": round(elapsed, 2), "blender_jobs": len(jobs) - previous, "model": report}
        print(f"{run} build {elapsed:.2f} ms, Blender jobs {len(jobs) - previous}, 1 GLB ({report['size']} bytes)")
    assert measurements["cold"]["model"]["sha256"] == measurements["warm"]["model"]["sha256"]
    assert projects["cold"] != projects["warm"]
    for run, project in projects.items():
        result = await observe(project, tmp_path / run, ir)
        print(run, result["godot"], result["renderer"], result["scenes"], result["seat_meshes"],
              "seat mesh,", result["instances"], "instances, changed", result["changed"])
        if run == "cold":
            measurements["import"] = result
        else:
            assert measurements["import"] == result
    # Two independent candidates request the same new material on a cold key.
    metal = chairs()
    for recipe in metal.asset_recipes:
        recipe.materials[1].kind = "metal"
    pair = await asyncio.gather(*(godot_v3.build_model_candidate("hall", metal, workspace_path=tmp_path)
                                  for _ in range(2)))
    reports = [json.loads(next(candidate.glob("models/*/report.json")).read_bytes()) for candidate in pair]
    assert len(jobs) == 2 and sorted(r["cache_hit"] for r in reports) == [False, True]
    assert reports[0]["sha256"] == reports[1]["sha256"] != measurements["cold"]["model"]["sha256"]
    measurements["concurrent_metal"] = {
        "requests": len(pair), "blender_jobs": len(jobs) - 1, "sha256": reports[0]["sha256"],
    }
    print("New metal legs", measurements["concurrent_metal"])
    output = Path(os.getenv("IR3_CACHE_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-cache"))
    output.mkdir(parents=True, exist_ok=True)
    (output / "measurements.json").write_text(json.dumps(measurements, indent=2, sort_keys=True) + "\n")
    shutil.copyfile(tmp_path / "warm/output/frame-1.png", output / "chairs.png")
