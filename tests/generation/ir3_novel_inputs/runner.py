"""One real start per text. Reuse H46's publication and observation path, never its series."""

import asyncio
import gzip
import json
import re
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import httpx

from backend.core.paths import REPO_ROOT
from backend.services.billing_service import BillingService
from tests.generation import ir3_web_live as web
from tests.generation.ir3_benchmark import runner as benchmark
from tests.generation.ir3_benchmark.corpus import sha

from .corpus import PINS, ROOT, load


def sources():
    modules = REPO_ROOT / "backend/services"
    files = [
        *[ROOT / name for name in (*PINS, "corpus.py", "runner.py", "live.py")],
        *(ROOT.parent / "ir3_benchmark").glob("*.py"),
        benchmark.PROBE,
        benchmark.DRIVER,
        *[modules / name for name in ("ir3_planner.py", "hybrid_plan.py", "cafe_plan.py", "llm_client.py")],
        *(modules / "godot_v3").glob("*.py"),
    ]
    return {str(p.relative_to(REPO_ROOT)): sha(p.read_bytes()) for p in sorted(files)}


def summarize(profile, rows):
    cases, _ = load()
    by_id = {row.id: row for row in rows}
    if set(by_id) - {case.id for case in cases} or any(row.profile != profile for row in rows):
        raise ValueError("Mixed H47 cohort")
    ids = Counter(r.id for r in rows)
    projects = Counter(r.project_id for r in rows if r.project_id)
    results = []
    for case in cases:
        row = by_id.get(case.id)
        reason = None
        if not row:
            reason = "missing"
        elif ids[row.id] > 1 or projects[row.project_id] > 1:
            reason = "duplicate"
        result = benchmark.assess(case, row, reason)
        result["wallet"] = None
        if not reason and row.worker and row.worker.trace.samples:
            result["wallet"] = {k: v for k, v in row.worker.trace.samples[-1].inventory.items() if v}
        results.append(result)
    # Both traces must match every intermediate checkpoint. A changed ZIP or project ID alone proves nothing.
    left, right = results[:2]
    distinct = bool(
        left["passed"] and right["passed"] and left["built"] and right["built"] and left["wallet"] != right["wallet"]
    )
    return {"rows": results, "price_pair_verified": distinct, "won": sum(r["won"] for r in results)}


async def negative(api, probe):
    response = await api.post(web.START, json={"text_description": probe["text"]}, timeout=180)
    result = {"status": response.status_code, "code": None, "unsupported": []}
    if response.status_code == probe["status"]:
        data = response.json()
        detail = data.get("detail")
        if isinstance(detail, dict) and detail.get("code") == probe["code"] and "project_id" not in data:
            names = detail.get("unsupported")
            if isinstance(names, list) and all(isinstance(n, str) and re.fullmatch(r"[\w-]{1,128}", n) for n in names):
                result.update(code=detail["code"], unsupported=names)
    return result


async def run(api, root: Path, profile, browser, *, usage=None, timeout=480):
    cases, probe = load()
    # All five texts have now been used. Even a checkout without the archive is a regression.
    series = "scripted" if profile == "scripted" else "regression"
    versions = sources()
    with (root / "hashes.json").open("x") as stream:
        json.dump(versions, stream, indent=2)
        stream.write("\n")
    rows, costs = [], {}
    report = {
        "profile": profile,
        "series": series,
        "started": datetime.now(UTC).isoformat(),
        "pins": PINS,
        "negative": None,
    }
    billing = BillingService()

    def save():
        report.update(summarize(profile, rows))
        for result in report["rows"]:
            result["cost"] = costs.get(result["id"])
        temp = root / "summary.tmp"
        temp.write_text(json.dumps(report, indent=2) + "\n")
        temp.replace(root / "summary.json")

    save()
    for case in [*cases, None]:
        key = case.id if case else "negative"
        folder = root / key
        folder.mkdir()
        row = benchmark.Row(id=key, case_sha256=case.sha256 if case else PINS["negative.json"], profile=profile)
        before = (await billing.get_balance(1))["generation"]
        if usage is not None:
            usage.clear()
        start = time.perf_counter()
        try:
            async with asyncio.timeout(timeout):
                if case:
                    await benchmark.attempt(api, case, row, folder, browser)
                else:
                    report["negative"] = await negative(api, probe)
        except (TimeoutError, httpx.TimeoutException):
            row.error, row.timed_out = "Timeout", True
        except httpx.HTTPStatusError as exc:
            row.error = f"HTTP {exc.response.status_code}"
        except Exception as exc:
            row.error = type(exc).__name__  # No provider responses or credentials in the archive.
        row.seconds = round(time.perf_counter() - start, 3)
        cost = {
            "seconds": row.seconds,
            "generation_debits": before - (await billing.get_balance(1))["generation"],
            "model_calls": len(usage) if usage is not None else None,
            "prompt_tokens": sum(u[0] for u in usage) if usage else None,
            "completion_tokens": sum(u[1] for u in usage) if usage else None,
            "zip_bytes": (folder / f"{row.project_id}.zip").stat().st_size if row.zip_sha256 else None,
        }
        if case:
            costs[key] = cost
            rows.append(row)
            (folder / "row.json.gz").write_bytes(gzip.compress(row.model_dump_json().encode(), mtime=0))
        else:
            refusal = report["negative"] or {"unsupported": []}
            refusal.update(
                error=row.error,
                cost=cost,
                passed=cost["generation_debits"] == probe["generation_debits"]
                and any(
                    re.fullmatch(probe["mechanic"], word, re.I)
                    for name in refusal["unsupported"]
                    for word in re.split("[-_]", name)
                ),
            )
            report["negative"] = refusal
        save()
        verdict = report["rows"][len(rows) - 1] if case else report["negative"]
        print(key, verdict.get("failure") or verdict["passed"], row.error or "", cost, flush=True)
    if sources() != versions:
        raise ValueError("H47 inputs or implementation changed during collection")
    return report
