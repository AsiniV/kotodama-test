"""Read-only checks on a private H46 or Phase 41 run. Never archive DBs, credentials or provider logs."""

import gzip
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import UUID

from backend.schemas.api_schemas import PlannedGame3D
from backend.services.billing_service import operation_key
from backend.services.godot_v3 import round_trip
from backend.services.godot_v3.route import REPORT, Trace
from backend.services.godot_v3.targeted_repair import digest
from backend.services.ir3_planner import assemble_game_ir_v3, is_web_plan
from tests.generation import ir3_web_budget as budget
from tests.generation.ir3_benchmark import corpus, runner
from tests.generation.ir3_benchmark.score import require
from tests.generation.prompt_benchmark import score as adventure


def read_ledger(database: Path):
    """Use only the dedicated test database. Count even charges with no matching job."""
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        jobs = []
        for record in db.execute("""
            SELECT p.user_id, j.project_id, j.operation_id, j.status, j.attempts,
                   (j.lease_id IS NOT NULL OR j.lease_until IS NOT NULL) AS leased,
                   json_extract(j.wizard, '$.text_description') AS prompt,
                   w.run_id, w.job_id, w.status AS publication
            FROM generation_jobs j
            LEFT JOIN projects p ON p.id = j.project_id
            LEFT JOIN project_web_builds w ON w.project_id = j.project_id
            ORDER BY j.rowid
        """):
            job = dict(record)
            for key in ("project_id", "operation_id", "run_id", "job_id"):
                if job[key]:
                    job[key] = str(UUID(job[key]))
            job["prompt_sha256"] = corpus.sha(job.pop("prompt").encode())
            jobs.append(job)
        charges = [dict(row) for row in db.execute("""
            SELECT user_id, project_id, token_type, reason, delta, ref_id, idempotency_key
            FROM token_ledger WHERE reason IN ('consume', 'refund') ORDER BY id
        """)]
        for entry in charges:
            if entry["project_id"]:
                entry["project_id"] = str(UUID(entry["project_id"]))
        return {
            "jobs": jobs,
            "charges": charges,
            "reservations": db.execute("SELECT count(*) FROM project_token_reservations").fetchone()[0],
            "projects": db.execute("SELECT count(*) FROM projects").fetchone()[0],
            "publications": db.execute("SELECT count(*) FROM project_web_builds").fetchone()[0],
        }


def zip_hash(row):
    return row.zip_sha256 if isinstance(row, runner.Row) else row.web_sha256


def reconcile(cases, rows, ledger):
    """Billing follows generation success, even when the independent replay later fails."""
    require([r.id for r in rows] == [c.id for c in cases], "case order")
    admitted = [(c, r) for c, r in zip(cases, rows, strict=True) if r.project_id]
    require(ledger["reservations"] == 0, "outstanding reservation")
    require(len(admitted) == ledger["projects"] == ledger["publications"] == len(ledger["jobs"]), "job count")
    expected = []
    for (case, row), job in zip(admitted, ledger["jobs"], strict=True):
        pid = row.project_id
        require(job["prompt_sha256"] == corpus.sha(case.text.encode()), "wrong prompt")
        require(job["user_id"] == 1 and job["project_id"] == pid == row.run_id == job["operation_id"], "owner/run")
        require(not job["leased"] and job["attempts"] == 1, "claim or lease")
        require(job["run_id"] == pid and job["job_id"] == row.job_id, "stale release")
        require(job["status"] in ("failed", "completed"), "unfinished job")
        if job["status"] == "completed":
            expected.append({
                "user_id": 1, "project_id": pid, "token_type": "generation", "reason": "consume",
                "delta": -1, "ref_id": pid, "idempotency_key": operation_key("consume", 1, pid),
            })
        if zip_hash(row):
            require(row.job_id and job["status"] == "completed" and job["publication"] == "ready", "unpublished ZIP")
    require(ledger["charges"] == expected, "generation debits")


def starts(log: Path, cases):
    """One HTTP start before each flushed verdict. Retain the HTTP code even for previews."""
    posts = []
    pending = None
    for line in log.read_text().splitlines():
        if "HTTP Request: POST " in line and "/api/v1/" in line:
            match = re.search(r'/api/v1/generation/start-prompt "HTTP/1.1 (\d{3}) ', line)
            require(match and pending is None, "unexpected or repeated POST")
            pending = int(match[1])
        if re.match(r"^(hyb|adv)-\d\d ", line):
            require(pending is not None, "missing POST")
            posts.append([line.split()[0], pending])
            pending = None
    require(pending is None and [p[0] for p in posts] == [c.id for c in cases], "incomplete POST log")
    return posts


def check_attempts(cases, rows, receipt):
    """Check the same identities on the original evidence and its compact offline copy."""
    reconcile(cases, rows, receipt["ledger"])
    for row, (case_id, status) in zip(rows, receipt["posts"], strict=True):
        require(row.id == case_id, "POST order")
        if row.error and row.error.startswith("HTTP "):
            require(row.error == f"HTTP {status}", "refusal status")
        else:
            require(status == 200, "start status")
    files = receipt["downloads"]
    require(set(files) == {row.id for row in rows if zip_hash(row)}, "download IDs")
    for row in rows:
        if not zip_hash(row):
            continue
        file = files[row.id]
        require(file["zip_sha256"] == zip_hash(row) and file["zip_bytes"] > 0, "download hash")
        if isinstance(row, runner.Row) and row.browser:
            require(row.browser["chromium"] == budget.PROFILE["chromium"], "browser version")
            require(file["pcm_sha256"] == row.browser["pcm_sha256"], "recording hash")


def verify_files(root, workspace, row):
    """Compare every download member with the matching publication, without extracting the ZIP."""
    hybrid = isinstance(row, runner.Row)
    pid = str(UUID(row.project_id))
    job = str(UUID(row.job_id))
    folder = root / row.id
    data = (folder / (f"{pid}.zip" if hybrid else "web.zip")).read_bytes()
    signature = budget.sha(data)
    require(signature == zip_hash(row), "download hash")
    budget.archive_files(data, workspace / "exports" / "1" / pid / job / f"{pid}_web.html")
    files = {"zip_sha256": signature, "zip_bytes": len(data)}
    if hybrid:
        source = workspace / ".web-sources" / pid / pid
        require(digest(source) == row.candidate_sha256 == digest(workspace / pid / "godot_project"), "source hash")
        if row.worker:
            frames = sorted(budget.sha(p.read_bytes()) for p in (folder / "worker").glob("frame-*.png"))
            require(frames == sorted(row.worker.frames), "worker frames")
        if row.browser:
            files["pcm_sha256"] = budget.sha((folder / "browser.wav").read_bytes())
            require(files["pcm_sha256"] == row.browser["pcm_sha256"], "recording hash")
    return files


def audit(root, workspace, database, log, *, hybrid):
    cases = corpus.load_cases() if hybrid else adventure.load_cases()
    if hybrid:
        rows = [runner.Row.model_validate_json((root / c.id / "row.json").read_bytes()) for c in cases]
    else:
        rows = [adventure.Row.model_validate_json(line) for line in (root / "results.jsonl").read_bytes().splitlines()]
    require([r.id for r in rows] == [c.id for c in cases], "case order")
    require(all(row.profile == "live" for row in rows), "scripted series")
    report = runner.summarize("live", rows) if hybrid else adventure.summarize("live", rows)
    require(report == json.loads((root / "summary.json").read_bytes()), "changed verdicts")
    receipt = {
        "posts": starts(log, cases),
        "ledger": read_ledger(database),
        "downloads": {r.id: verify_files(root, workspace, r) for r in rows if zip_hash(r)},
    }
    check_attempts(cases, rows, receipt)
    return receipt


def prepublication(workspace: Path, database: Path, receipt: dict) -> bytes:
    """Archive only validated plan data and the first worker proof of each successful H46 job."""
    proofs = {}
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for case, job in zip(corpus.load_cases(), receipt["ledger"]["jobs"], strict=True):
            pid = UUID(job["project_id"])
            record, = db.execute("SELECT wizard FROM generation_jobs WHERE project_id = ?", (pid.hex,))
            game = PlannedGame3D.model_validate_json(record[0])
            require(game.text_description == case.text and is_web_plan(game.plan), "unexpected job plan")
            require(assemble_game_ir_v3(game.plan) == game.game_ir, "changed IR")
            log = workspace / str(pid) / "playtests/run-1/bot.log"
            trace, = (
                Trace.model_validate_json(line.removeprefix(REPORT))
                for line in log.read_text().splitlines() if line.startswith(REPORT)
            )
            round_trip.verify(game.plan, trace)
            proofs[case.id] = {
                "project_id": str(pid),
                "plan": game.plan.model_dump(exclude_defaults=True),
                "trace": trace.model_dump(exclude_defaults=True),
            }
    return gzip.compress(json.dumps(proofs, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", choices=("h46", "phase41"))
    for name in ("root", "workspace", "database", "log"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--h10", type=Path, help="write the verified H10 plans and traces of a complete H46 run")
    args = parser.parse_args()
    if args.h10 and args.corpus != "h46":
        parser.error("--h10 requires h46")
    receipt = audit(args.root, args.workspace, args.database, args.log, hybrid=args.corpus == "h46")
    if args.h10:
        data = prepublication(args.workspace, args.database, receipt)
        with args.h10.open("xb") as output:
            output.write(data)
    print(json.dumps(receipt, indent=2))
