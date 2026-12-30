"""Opt-in H44. Local inference, isolated GLB and Godot workers, then Chromium on owner ZIP bytes."""

import asyncio
import gzip
import json
import os
import socket
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import pytest
import uvicorn
from starlette.applications import Starlette
from starlette.responses import Response
from starlette.routing import Route

from backend.api.preview import GAME_MEDIA
from backend.core import paths
from backend.models.schemas import GenerationJob, Project
from backend.schemas.agent_schemas import GameIRV3
from backend.services import godot_protocol as wire
from backend.services.export_service import ExportConfig, GodotExportService
from backend.services.godot_v3 import build_model_candidate
from backend.services.web_build import web_entry
from tests.generation import ir3_hybrid_loop_live as loop
from tests.generation import ir3_web_budget as budget
from tests.generation import ir3_web_live as web
from tests.live import ir3_blender_worker, ir3_save

web_cli, worker = web.web_cli, ir3_blender_worker.worker
PROFILE = budget.PROFILE
pytestmark = [
    *web.pytestmark[1:],  # Direct owner API, no Next.js proxy.
    pytest.mark.skipif(not os.getenv("IR3_GODOT_WORKER_PID"), reason="Set IR3_GODOT_WORKER_PID to read cgroups"),
    pytest.mark.skipif(os.getenv("IR3_WEB_GPU") != PROFILE["gpu"], reason="Set IR3_WEB_GPU=8060S for hardware WebGL"),
]


async def download(api, pid, job, folder):
    response = await api.get(f"{web.GEN}/{pid}/download?format=web")
    response.raise_for_status()
    data = response.content
    html = web_entry(pid, 1, job)
    files = budget.archive_files(data, html)
    (folder / f"{pid}.zip").write_bytes(data)
    info = {
        "project_id": pid, "job_id": job, "zip_bytes": len(data), "zip_sha256": budget.sha(data),
        "members": {name: len(blob) for name, blob in sorted(files.items())},
    }
    return info, files


async def generate(api, ownership_db, folder):
    # All weights are already local and loaded. The first planning request primes inference.
    prompt = {"text_description": budget.CASE["text"]}
    planning = []
    for _ in range(PROFILE["warmups"] + PROFILE["measurements"]):
        start = time.perf_counter()
        response = await api.post(web.START + "?plan_only=true", json=prompt, timeout=120)
        response.raise_for_status()
        assert response.json()["progression_check"]["status"] == "reachable"
        planning.append(round(time.perf_counter() - start, 3))
    start = time.perf_counter()
    response = await api.post(web.START, json=prompt, timeout=120)
    response.raise_for_status()
    pid = response.json()["project_id"]
    async with asyncio.timeout(180):
        while True:
            result = await web.status(api, pid)
            release = result["web_export"]
            if release["status"] in ("ready", "blocked", "failed"):
                break
            await asyncio.sleep(0.25)
    timing = {
        "planner_warmup_s": planning[0], "planner_s": planning[1:],
        "planner_summary_s": budget.distribution(planning[1:]),
        "prompt_to_ready_s": round(time.perf_counter() - start, 3),
    }
    assert release["status"] == "ready" and release["run_id"] == pid, result
    assert result["result"]["rooms_visited"] == ["cafe", "dungeon", "cafe", "dungeon", "cafe"]
    base = await download(api, pid, release["job_id"], folder)
    worker_log = (paths.project_workspace(pid) / "playtests/run-1/bot.log").read_text()
    timing["worker_renderer"] = next(line for line in worker_log.splitlines() if line.startswith("OpenGL API"))
    async with ownership_db.begin() as db:
        job = await db.get(GenerationJob, pid)
        ir = GameIRV3.model_validate(job.wizard["game_ir"])
        dense_id, dense_job = str(uuid4()), str(uuid4())
        db.add(Project(id=dense_id, name="H44 dense", user_id=1))
    start = time.perf_counter()
    project = await build_model_candidate(
        dense_id, budget.dense_scene(ir), workspace_path=paths.project_workspace(dense_id)
    )
    timing["dense_assembly_s"] = round(time.perf_counter() - start, 3)
    start = time.perf_counter()
    config = ExportConfig(
        project_path=project, output_path=web_entry(dense_id, 1, dense_job), platform="web", preset_name="Web"
    )
    from backend.services.release_policy import review
    await review(project, budget.dense_scene(ir))
    from backend.services import delivery
    delivery.admit(dense_id, 1, None, project)
    export = await GodotExportService().export_project(config)
    assert export.success, export.error_message
    timing.update(dense_export_s=round(time.perf_counter() - start, 3), godot=export.godot_version)
    dense = await download(api, dense_id, dense_job, folder)
    print("Generator", timing, flush=True)
    return timing, dict(zip(budget.SCENES, (base, dense), strict=True))


@asynccontextmanager
async def serve(files):
    """No filesystem routes, Playwright request interception or Studio caches."""
    async def game(request):
        name = request.path_params["name"]
        if name not in files:
            return Response(status_code=404)
        return Response(files[name], media_type=GAME_MEDIA[Path(name).suffix], headers={
            "Cache-Control": "public, max-age=3600, immutable",
            "Cross-Origin-Opener-Policy": "same-origin",
            "Cross-Origin-Embedder-Policy": "require-corp",
        })

    app = Starlette(routes=[Route("/{name}", game)])
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, lifespan="off", access_log=False, log_level="warning"))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    await asyncio.sleep(0.01)
            yield f"http://127.0.0.1:{sock.getsockname()[1]}"
        finally:
            server.should_exit = True
            await task


async def sample_memory(cdp, samples):
    """Only processes of the isolated benchmark browser, not the runner or model."""
    while True:
        processes = (await cdp.send("SystemInfo.getProcessInfo"))["processInfo"]
        rss = 0
        for proc in processes:
            try:
                status = Path(f"/proc/{proc['id']}/status").read_text()
            except FileNotFoundError:
                continue
            rss += sum(int(line.split()[1]) for line in status.splitlines() if line.startswith("VmRSS:"))
        samples.append(rss)
        await asyncio.sleep(0.2)


async def measure(context, cdp, origin, info, folder, cache, index):
    pid = info["project_id"]
    page = await context.new_page()
    storage = await context.new_cdp_session(page)
    await storage.send("Storage.clearDataForOrigin", {"origin": origin, "storageTypes": "local_storage"})
    if cache == "cold":
        await storage.send("Network.clearBrowserCache")
    await storage.detach()
    await page.add_init_script("window.h44Key = " + json.dumps(ir3_save.key(pid)))
    await page.add_init_script(path=Path(__file__).with_suffix(".js"))
    trace = {
        "text": budget.CASE["text"], "oracle_sha256": budget.sha(loop.FIXTURE.read_bytes()),
        "project_id": pid, "zip_sha256": info["zip_sha256"], "cache": cache, "index": index,
        "starts": [], "events": [], "samples": {}, "rss_kib": [],
    }

    async def observe(frame, intervals):
        memory.cancel()
        trace.update(await frame.evaluate("() => h44Read()"))
        trace["raf_ms"] = intervals
        print(cache, index, trace["first_control_ms"], len(trace["frames"]), trace["transfer"], trace["changes"],
              flush=True)

    memory = asyncio.create_task(sample_memory(cdp, trace["rss_kib"]))
    try:
        await loop.play(page, folder, budget.CASE, trace, archive_url=f"{origin}/{pid}_web.html", observe=observe)
    finally:
        memory.cancel()
        await page.close()
        if not memory.cancelled():
            await memory
        with gzip.open(folder / f"{cache}-{index}.json.gz", "wt") as stream:
            json.dump(trace, stream, separators=(",", ":"), ensure_ascii=False)
    loop.check_web(budget.CASE, trace)
    return trace


def host(worker):
    from backend.core.config import get_settings

    proc = Path("/proc") / str(int(os.environ["IR3_GODOT_WORKER_PID"]))
    assert (proc / "root" / wire.SOCKET.lstrip("/")).samefile(get_settings().godot_worker_socket)
    assert (proc / "ns/net").readlink() != Path("/proc/self/ns/net").readlink()
    group = Path("/sys/fs/cgroup") / (proc / "cgroup").read_text().strip().split("::")[1].lstrip("/")
    limits = ("cpu.max", "memory.max", "memory.swap.max", "pids.max", "memory.peak", "pids.peak")
    return {
        "os": Path("/etc/fedora-release").read_text().strip(),
        "cpu": next(s.split(":")[1].strip() for s in Path("/proc/cpuinfo").read_text().splitlines()
                    if s.startswith("model name")),
        "power": Path("/etc/tuned/active_profile").read_text().strip(),
        "governor": Path("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor").read_text().strip(),
        "worker": {k: (group / k).read_text().strip() for k in limits},
        "blender": {k: (worker / k).read_text().strip() for k in limits},
        "tmpfs_bytes": os.statvfs(proc / "root/tmp").f_blocks * os.statvfs(proc / "root/tmp").f_frsize,
        "max_bytes": wire.MAX_BYTES, "max_files": wire.MAX_FILES, "max_seconds": wire.MAX_SECONDS,
    }


async def test_profile(ownership_db, bearer_for, monkeypatch, tmp_path, memory_progress, worker):
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    root = Path(os.getenv("IR3_BUDGET_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-web-budget"))
    folder = root / started
    folder.mkdir(parents=True)
    async with web.owner_session(ownership_db, bearer_for, monkeypatch, tmp_path, memory_progress) as session:
        chromium, args, api, _ = session
        args = [*args, "--disk-cache-size=536870912"]
        width, height = PROFILE["viewport"]
        context = await chromium.launch_persistent_context(
            tmp_path / "chromium", executable_path=web.CHROMIUM, args=args,
            viewport={"width": width, "height": height}, device_scale_factor=PROFILE["device_scale_factor"],
        )
        try:
            assert context.browser.version == PROFILE["chromium"]
            cdp = await context.browser.new_browser_cdp_session()
            features = (await cdp.send("SystemInfo.getInfo"))["gpu"]["featureStatus"]
            assert features["webgl"] == "enabled"
            timing, packages = await generate(api, ownership_db, folder)
            report = {
                "started": started, "profile": PROFILE, "flags": args, "webgl": features["webgl"],
                "host": host(worker), "generation": timing, "scenes": {},
            }
            assert "MAX+ 395" in report["host"]["cpu"] and "45" in report["host"]["os"]
            print("Host", report["host"], "Evidence", folder, flush=True)
            (folder / "report.json").write_text(json.dumps(report, indent=2) + "\n")
            for name, (info, files) in packages.items():
                target = folder / name
                target.mkdir()
                scene = report["scenes"][name] = {"package": info}
                print(name, info, flush=True)
                runs = {cache: [] for cache in budget.CACHES}
                async with serve(files) as origin:
                    for index in range(PROFILE["warmups"] + PROFILE["measurements"]):
                        for cache in budget.CACHES:
                            trace = await measure(context, cdp, origin, info, target, cache, index)
                            print("Measured", name, cache, index, budget.summarize(trace, info), flush=True)
                            runs[cache].append(trace)
                scene["renderer"] = trace["renderer"]
                for cache in budget.CACHES:
                    scene[cache] = budget.score(info, cache, runs[cache])
                (folder / "report.json").write_text(json.dumps(report, indent=2) + "\n")
        finally:
            await context.close()
    failures = [(name, cache, f) for name, scene in report["scenes"].items()
                for cache in budget.CACHES for f in scene[cache]["failures"]]
    assert not failures, failures
