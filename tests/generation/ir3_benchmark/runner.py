"""One owner start per ID. An interrupted or rejected series has the same denominator."""

import asyncio
import json
import time
from collections import Counter
from pathlib import Path
from typing import Literal
from uuid import UUID

import httpx
from pydantic import BaseModel, ConfigDict

from backend.api import generation
from backend.core import paths
from backend.services.godot_v3.route import DRIVER
from backend.services.godot_v3.targeted_repair import digest
from backend.services.web_build import source_root
from tests.generation import ir3_web_live as web
from tests.generation.ir3_web_budget_live import download

from . import score
from .corpus import BROWSER, CORPUS_SHA256, MANIFEST, inputs, load_cases, sha
from .worker import PROBE, Observation, replay

Profile = Literal["live", "scripted"]


class Row(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True, allow_inf_nan=False)
    id: str
    case_sha256: str
    profile: Profile
    project_id: str | None = None
    run_id: str | None = None
    job_id: str | None = None
    zip_sha256: str | None = None
    candidate_sha256: str | None = None
    published_sha256: str | None = None
    worker: Observation | None = None
    browser: dict | None = None
    stage: str | None = "start-prompt"
    error: str | None = None
    timed_out: bool = False
    seconds: float = 0


def assess(case, row, invalid=None):
    result = {
        "id": case.id,
        "case_sha256": case.sha256,
        "built": False,
        "passed": False,
        "media": False,
        "browser": False if case.browser else None,
        "won": False,
        "failure": invalid,
    }
    if invalid:
        return result
    result.update(row.model_dump(exclude={"worker", "browser"}))
    result["built"] = bool(
        row.project_id
        and row.project_id == row.run_id
        and row.job_id
        and row.zip_sha256
        and row.candidate_sha256
        and row.candidate_sha256 == row.published_sha256
    )
    if row.id != case.id or row.case_sha256 != case.sha256:
        result["failure"] = "case hash"
        return result
    if row.worker:
        if not row.candidate_sha256 or row.worker.snapshot != row.candidate_sha256:
            result["failure"] = "snapshot"
        else:
            result["media"] = score.media(case, row.worker)
            try:
                score.verify(case, row.worker, row.project_id)
                result["passed"] = True
            except ValueError as exc:
                result["failure"] = str(exc)
    if case.browser and row.browser and result["built"]:
        from .browser import verify_browser

        try:
            verify_browser(case, row.browser, row.project_id, row.zip_sha256)
            result["browser"] = True
        except (ValueError, KeyError, TypeError, IndexError):
            result["browser"] = False
    if row.timed_out or row.error or row.stage:
        result["failure"] = row.stage or row.error or "timeout"
    if not result["failure"]:
        for key in ("built", "passed", "media", "browser"):
            if result[key] is False:
                result["failure"] = key
                break
    result["won"] = result["failure"] is None
    return result


def summarize(profile, rows):
    cases = load_cases()
    by_id = {r.id: r for r in rows}
    if profile not in ("live", "scripted") or any(r.profile != profile for r in rows):
        raise ValueError("Mixed profiles")
    if by_id.keys() - {c.id for c in cases}:
        raise ValueError("Unknown ID")
    ids = Counter(r.id for r in rows)
    projects = Counter(r.project_id for r in rows if r.project_id)
    results = []
    for case in cases:
        row = by_id.get(case.id)
        reason = None
        if not row:
            reason = "missing"
        elif ids[case.id] != 1 or projects[row.project_id] > 1:
            reason = "duplicate"
        results.append(assess(case, row, reason))
    counts = {key: sum(r[key] is True for r in results) for key in ("built", "passed", "media", "browser", "won")}
    return dict(
        profile=profile,
        corpus=CORPUS_SHA256,
        total=len(cases),
        browser_total=len(BROWSER),
        pass_percent=100 * counts["won"] / len(cases) if profile == "live" else None,
        **counts,
        rows=results,
    )


async def attempt(api, case, row, folder, browser):
    response = await api.post(web.START, json={"text_description": case.text}, timeout=180)
    start = response.raise_for_status().json()
    if start.get("status") == "planned":
        row.error = "PlanOnly"
        return
    pid = row.project_id = str(UUID(start["project_id"]))
    row.run_id = start["run_id"]
    score.require(start["success"] and row.run_id == pid, "new project")
    row.stage = "generation"
    while True:
        status = await web.status(api, pid)
        release = status["web_export"]
        score.require(status["project_id"] == status["run_id"] == release["run_id"] == pid, "stale publication")
        if status["status"] == "failed" or release["status"] in {"blocked", "failed"}:
            row.timed_out = bool((status["result"] or {}).get("playtest_timed_out"))
            row.error = "GenerationFailed" if status["status"] == "failed" else "WebFailed"
            return
        if status["status"] == "completed" and release["status"] == "ready":
            break
        await asyncio.sleep(0.25)
    row.stage = "publication"
    score.require(status["is_3d"] and status["result"]["success"], "wrong pipeline")
    row.job_id = str(UUID(release["job_id"]))
    info, files = await download(api, pid, row.job_id, folder)
    current = await web.status(api, pid)
    score.require(current["run_id"] == pid and current["web_export"] == release, "changed release")
    row.zip_sha256 = info["zip_sha256"]
    row.stage = "snapshot"
    checkpoint = await generation.get_orchestrator().get_checkpoint_state("1", pid)
    score.require(checkpoint["wizard_input"].text_description == case.text, "wrong prompt")
    project = source_root(pid) / pid
    row.candidate_sha256 = checkpoint["candidate_sha256"]
    row.published_sha256 = digest(project)
    score.require(
        row.candidate_sha256 == row.published_sha256 == digest(paths.godot_project_path(pid)),
        "candidate differs from export",
    )
    tape = inputs(case.route)
    row.stage = "worker"
    try:
        row.worker = await replay(project, folder, tape, row.candidate_sha256)
    except (TimeoutError, OSError, ValueError) as exc:
        # The independent browser run is still useful if worker observation failed.
        row.timed_out = isinstance(exc, TimeoutError)
        row.error = type(exc).__name__
    if case.browser:
        row.stage = "browser"
        row.browser = await browser(files, pid, project, folder, tape, row.zip_sha256)
    row.stage = None if row.worker else "worker"


async def run(api, root: Path, profile: Profile, browser, *, timeout=480):
    cases = load_cases()
    sources = [
        DRIVER,
        MANIFEST,
        PROBE,
        *(PROBE.with_name(name + ".py") for name in ("browser", "runner", "worker", "score", "corpus", "live")),
    ]
    versions = {p.name: sha(p.read_bytes()) for p in sources}
    (root / "hashes.json").write_text(json.dumps(versions, indent=2) + "\n")
    rows = []
    summary = root / "summary.json"

    def save():
        result = summarize(profile, rows)
        temp = summary.with_suffix(".tmp")
        temp.write_text(json.dumps(result, indent=2) + "\n")
        temp.replace(summary)
        return result

    save()
    for case in cases:
        folder = root / case.id
        folder.mkdir()
        row = Row(id=case.id, case_sha256=case.sha256, profile=profile)
        start = time.perf_counter()
        try:
            async with asyncio.timeout(timeout):
                await attempt(api, case, row, folder, browser)
        except (TimeoutError, httpx.TimeoutException):
            row.error, row.timed_out = "Timeout", True
        except httpx.HTTPStatusError as exc:
            row.error = f"HTTP {exc.response.status_code}"
        except Exception as exc:
            # No exception bodies, bearer headers or provider URLs in evidence.
            row.error = type(exc).__name__
        row.seconds = round(time.perf_counter() - start, 3)
        (folder / "row.json").write_text(row.model_dump_json() + "\n")
        rows.append(row)
        result = save()["rows"][len(rows) - 1]
        print(case.id, result["failure"] or "won", row.error or "", row.seconds, flush=True)
    score.require(versions == {p.name: sha(p.read_bytes()) for p in sources}, "code changed during series")
    return save()
