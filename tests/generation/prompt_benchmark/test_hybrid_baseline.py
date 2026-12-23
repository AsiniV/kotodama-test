"""H01 re-scores the two archived Phase 41d.18 series without starting any services."""

import hashlib
import json
from pathlib import Path

import pytest

from tests.generation.prompt_benchmark import score
from tests.generation.prompt_benchmark.runner import DRIVER

ARCHIVE = Path(__file__).parents[1] / "artifacts" / "phase-41d.18"
# The candidate produced the games. The later main revision includes their evidence.
CANDIDATE = "55928cbd667226382f5fda9b71a1894b3011947e"
ACCEPTED_MAIN = "965c34f3d06f685b962fcec275deaf0bd1d5a583"
EVIDENCE_URL = f"https://github.com/AsiniV/kotodama-test/blob/{ACCEPTED_MAIN}/tests/generation/artifacts/{ARCHIVE.name}"
# Both environment.log files record these SHA-256 digests at CANDIDATE.
SOURCES = {
    score.MANIFEST: "170e896436dbc8a9eb2ef472527edcee895352e2ce46a8ca50675b9c5350987e",
    Path(score.__file__): "9012afbabdc75a0c1ee268435a7cc8f06f8515c8ea052493ec6f4d6009302474",
    DRIVER: "893bfe2734cc5f30fb357af6a0f284fbfd6dc76f7446dbf97c2aa8678605966e",
}


def test_phase_41_provenance():
    checksums = (ARCHIVE / "SHA256SUMS").read_bytes()
    assert hashlib.sha256(checksums).hexdigest() == "94392ff459a8b0c10dadf7bd01dfd1151ce7111e061f03841a58f5a056c2ce21"
    for line in checksums.decode().splitlines():
        digest, name = line.split("  ", 1)
        assert hashlib.sha256((ARCHIVE / name).read_bytes()).hexdigest() == digest, name

    print(f"Phase 41d.18 candidate {CANDIDATE}")
    for source, digest in SOURCES.items():
        assert hashlib.sha256(source.read_bytes()).hexdigest() == digest, source
        print(f"SHA-256 {source.name} {digest}")


def read_records(folder: Path) -> list[dict]:
    return [json.loads(line) for line in (folder / "results.jsonl").read_bytes().splitlines()]


def rescore(folder: Path) -> list[score.Row]:
    records = read_records(folder)
    # Row omits the saved verdicts. Only use them for comparison after scoring.
    rows = [score.Row.model_validate(record) for record in records]
    summary = score.summarize("live", rows)  # Also enforces manifest order and a single profile.
    wins = 0
    for case, row, saved in zip(score.load_cases(), rows, records, strict=True):
        assert row.versions["runner_git"] == CANDIDATE
        assert row.versions["corpus"] == SOURCES[score.MANIFEST]
        assert row.versions["driver"] == SOURCES[DRIVER]
        result = score.assess(case, row)
        assert result["passed"], f"{case.id} failed at {result['failure_stage']}"
        assert result["goal_passed"] and result["missing_slots"] == []
        assert result == saved, f"{case.id} differs from the saved verdict"
        wins += result["passed"]
    assert summary == {"profile": "live", "rows": 10, "pass_percent": 100}
    assert summary == json.loads((folder / "summary.json").read_bytes())
    print(f"Series {folder.name.upper()} passed {wins}/{summary['rows']}")
    return rows


def test_accepted_2d_series():
    print("\nOffline recalculation of historical observations. New hardware run scheduled for H48.")
    all_rows = []
    for batch in ("a", "b"):
        folder = ARCHIVE / batch
        rows = rescore(folder)
        all_rows.extend(rows)
        browser = (folder / "browser.log").read_text(encoding="utf-8").splitlines()
        for row in rows:
            if row.id in ("adv-01", "adv-04", "adv-10"):
                line = browser.index(f"{row.id} {row.web_sha256}") + 1
                print(f"Historical Chromium {batch.upper()} {row.id} {EVIDENCE_URL}/{batch}/browser.log#L{line}")

    for field in ("run_id", "job_id", "web_sha256"):
        assert len({getattr(row, field) for row in all_rows}) == 20, field


@pytest.mark.parametrize(
    ("change", "error", "reason"),
    [
        ("row order", ValueError, "Incomplete, duplicated or mixed profile"),
        ("event order", AssertionError, "adv-09 failed at goal"),
        ("missing observation", AssertionError, "adv-09 failed at runtime"),
        ("saved verdict", AssertionError, "adv-09 differs from the saved verdict"),
    ],
)
def test_reject_changed_evidence(tmp_path, change, error, reason):
    # Exercise the scorer independently of the archive checksum check.
    source = ARCHIVE / "a"
    records = read_records(source)
    beacons = records[8]
    if change == "row order":
        records.reverse()
    elif change == "event order":
        beacons["observation"]["events"].reverse()
    elif change == "missing observation":
        del beacons["observation"]
    else:
        beacons["passed"] = False
    (tmp_path / "results.jsonl").write_text("".join(json.dumps(row) + "\n" for row in records), encoding="utf-8")
    (tmp_path / "summary.json").write_bytes((source / "summary.json").read_bytes())
    with pytest.raises(error, match=reason):
        rescore(tmp_path)
