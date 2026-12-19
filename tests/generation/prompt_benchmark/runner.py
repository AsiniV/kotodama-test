"""Owner API -> published Web ZIP and input-only playback on the same worker snapshot."""
import asyncio
import hashlib
import json
import platform
import re
import shutil
import subprocess
import tempfile
from contextlib import contextmanager, suppress
from importlib.metadata import version
from io import BytesIO
from pathlib import Path
from time import monotonic
from typing import get_args
from uuid import UUID
from zipfile import ZipFile

import httpx
from PIL import Image

from backend.agents.playtester import BOT_SCRIPT
from backend.core import paths
from backend.schemas.agent_schemas import AssetSlot
from backend.schemas.api_schemas import GenerationResponse, ProjectStatusResponse, WebExportStatus
from backend.services import godot_dispatch, web_build

from .score import MANIFEST, Case, Observation, Row, assess, load_cases, summarize

GEN = "/api/v1/generation"
DRIVER = Path(__file__).with_name("route.gd")
SLOTS = get_args(AssetSlot)
FRAME_LIMIT = 2400
PREFIX = "Adventure:report "


def verified_zip(data: bytes, pid: str) -> str:
    """Check the actual download without extracting server-controlled paths."""
    with ZipFile(BytesIO(data)) as archive:
        for ext, magic in (("html", b"<html"), ("js", b""), ("pck", b"GDPC"), ("wasm", b"\0asm")):
            name = f"{pid}_web.{ext}"
            if archive.namelist().count(name) != 1:
                raise ValueError(name)
            content = archive.read(name)
            if not content or not (magic in content.lower() if ext == "html" else content.startswith(magic)):
                raise ValueError(name)
    return hashlib.sha256(data).hexdigest()


def inventory(project: Path) -> list[str]:
    actual = []
    for slot in SLOTS:
        for folder in ("assets", "assets/sprites"):
            file = project / folder / f"{slot}.png"
            if file.is_file():
                try:
                    with Image.open(file, formats=["PNG"]) as image:
                        image.verify()
                    actual.append(slot)
                    break
                except (ValueError, SyntaxError, OSError):
                    continue
    return actual


async def observe(case: Case, row: Row, folder: Path):
    # The automatic exporter took this immutable snapshot after the accepted playtest.
    source = web_build.source_root(row.project_id) / row.run_id
    output = folder / "runtime"
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp) / "game"
        await asyncio.to_thread(godot_dispatch.copy_project, source, project)
        row.actual_slots = inventory(project)
        shutil.copyfile(DRIVER, project / BOT_SCRIPT)
        worker = await godot_dispatch.dispatch(
            project, output, 90, kind="playtest", scenario={"max_frames": FRAME_LIMIT, "route": case.route},
        )
    row.versions["godot"] = worker["version"]
    if worker["status"] == "timeout":
        raise TimeoutError
    if worker["status"] != "ok":
        raise RuntimeError("Worker failed")
    logs = [(output / name).read_text(errors="replace") for name in ("import.log", "bot.log")]
    row.runtime_errors = sum(len(re.findall(r"ERROR:|CRITICAL:|Unhandled Exception|module_\w+.*ERROR", log, re.I))
                             for log in logs)
    report, = (line[len(PREFIX):] for line in logs[1].splitlines() if line.startswith(PREFIX))
    row.observation = Observation.model_validate_json(report)
    # IPC reserves two file names. Do not label an early finish as frame 2400.
    (output / f"frame-{FRAME_LIMIT}.png").rename(output / "final.png")
    for name in ("frame-1.png", "final.png"):
        with Image.open(output / name, formats=["PNG"]) as frame:
            frame.verify()


@contextmanager
def measure(row, name):
    start = monotonic()
    try:
        yield
    finally:
        row.seconds[name] = round(monotonic() - start, 4)


async def run_case(api: httpx.AsyncClient, case: Case, row: Row, folder: Path, poll: float):
    row.failure_stage = "start-prompt"
    with measure(row, "post"):
        response = await api.post(f"{GEN}/start-prompt", json={"text_description": case.text})
        admission = GenerationResponse.model_validate(response.raise_for_status().json())
        pid = str(UUID(admission.project_id))
        if not admission.success or admission.run_id != pid:
            raise ValueError("Invalid generation admission")
        row.project_id = row.run_id = pid

    with measure(row, "poll"):
        web = await wait_for_publication(api, row, poll)
    if web is None:
        return
    await download_web(api, row, folder, web)
    if not row.build:
        row.error = "WebExportFailed"
        if not (web_build.source_root(pid) / pid).is_dir():
            return
    row.failure_stage = "runtime" if row.build else "web"
    with measure(row, "runtime"):
        await observe(case, row, folder)
    if row.build:
        row.failure_stage = None


async def wait_for_publication(api: httpx.AsyncClient, row: Row, poll: float) -> WebExportStatus | None:
    pid = row.project_id
    row.failure_stage = "status"
    while True:
        status = ProjectStatusResponse.model_validate(
            (await api.get(f"{GEN}/status/{pid}")).raise_for_status().json()
        )
        web = status.web_export
        if status.project_id != pid or status.run_id != pid or not web or web.run_id != pid:
            raise ValueError("Stale run")
        row.job_id = web.job_id
        row.failure_stage = status.current_agent or "generation"
        if status.status in ("failed", "completed"):
            result = status.result or {}
            row.stability = result.get("stability_score")
            row.seed = result.get("level_seed")
            row.art_seeds = result.get("art_seeds", {})
            row.stage_seconds = result.get("stage_seconds", {})
            row.requested_slots = sorted(set(result.get("requested_slots", [])).intersection(SLOTS))
            if status.status == "failed" or result.get("success") is not True:
                row.timed_out = result.get("playtest_timed_out") is True
                row.failure_stage = "generation"
                detail = (await api.get(f"{GEN}/{pid}/runs/{pid}")).raise_for_status().json()
                if detail["run_id"] == pid:
                    row.failure_stage = next((e["stage"] for e in reversed(detail["events"])
                                              if e["stage"] != "failed"), "generation")
                row.error = "GenerationFailed"
                return None
            row.failure_stage = "web"
            if web.status not in ("waiting", "exporting"):
                return web
        await asyncio.sleep(poll)


async def download_web(api: httpx.AsyncClient, row: Row, folder: Path, web: WebExportStatus):
    pid = row.project_id
    if web.job_id:
        with suppress(httpx.HTTPError, ValueError, KeyError):
            # The export queue is process-local. Its history can expire before the bundle.
            job = (await api.get(f"/api/v1/export/status/{UUID(web.job_id)}")).raise_for_status().json()
            if job["run_id"] == pid and job["job_id"] == web.job_id and job["result"]:
                row.versions["export_godot"] = job["result"]["godot_version"]
                row.seconds["export"] = job["result"]["duration_seconds"]
                row.timed_out = (job.get("error_message") or "").startswith("Export timed out")
    if web.status == "ready" and web.job_id:
        with measure(row, "download"):
            data = (await api.get(f"{GEN}/{pid}/download?format=web")).raise_for_status().content
            row.web_sha256 = verified_zip(data, pid)
            current = (await api.get(f"{GEN}/status/{pid}")).raise_for_status().json()
            if current["run_id"] != pid or current["web_export"] != web.model_dump():
                raise ValueError("Publication changed during download")
            (folder / "web.zip").write_bytes(data)
            row.build = f"{row.id}/web.zip"


async def run(api: httpx.AsyncClient, root: Path, profile: str, *, timeout=3600, poll=2.0) -> Path:
    cases = load_cases()
    root.mkdir(exist_ok=True, parents=True)
    directory = Path(tempfile.mkdtemp(prefix=profile + "-", dir=root))
    versions = {
        "corpus": hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
        "driver": hashlib.sha256(DRIVER.read_bytes()).hexdigest(),
        "runner_git": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=paths.REPO_ROOT, text=True).strip(),
        "python": platform.python_version(), "langgraph": version("langgraph"), "fastapi": version("fastapi"),
        "api": None, "godot": None, "export_godot": None,
    }
    with suppress(httpx.HTTPError, ValueError, KeyError, TypeError):
        api_version = (await api.get("/health", timeout=5)).raise_for_status().json()["version"]
        if isinstance(api_version, str):
            versions["api"] = api_version
    rows = []
    with (directory / "results.jsonl").open("x", encoding="utf-8") as stream:
        for case in cases:
            folder = directory / case.id
            folder.mkdir()
            row = Row(id=case.id, profile=profile, versions=versions, report=f"{case.id}/report.json")
            with measure(row, "total"):
                try:
                    async with asyncio.timeout(timeout):
                        await run_case(api, case, row, folder, poll)
                except (TimeoutError, httpx.TimeoutException):
                    row.error = "Timeout"
                    row.timed_out = True
                except httpx.HTTPStatusError as exc:
                    row.error = f"HTTP {exc.response.status_code}"
                except Exception as exc:
                    # Never serialize bearer headers, URLs or provider exception text.
                    row.error = type(exc).__name__
            rows.append(row)
            result = assess(case, row)
            (directory / row.report).write_text(
                json.dumps(dict(result, case=case.model_dump()), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            print(json.dumps(result, ensure_ascii=False), file=stream, flush=True)
            print(case.id, result["failure_stage"] or "passed", row.error or "", row.seconds["total"], flush=True)
    summary = summarize(profile, rows)
    (directory / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(directory, summary)
    return directory
