"""Bind the four known splits, six discrepancies and the two live paths to full evidence."""

import json

from tests.live.r042.score import evidence
from tests.live.r043.score import reconcile, score
from tests.live.r043.trial import WORKER, profile
from tests.live.r044.live import identity
from tests.live.r044.seal import HERE, OUT, SPLITS, lines, read, sha
from tests.live.r044.strokes import restrict

FROZEN = OUT / "frozen"
N = "a6d5b74d6480e3e2b3b2872de846b3f59b991bdb9420526071d3054324d4711c"
VARIANT = "f2f6169a372178928c10d4012ead75694d845de51654498f90b8f537e872529c"
PINS = {
    HERE / "ink.jsonl": "772cdd878d280b3e49d3e37f6109961144a254da7a82caeb773412a71bae2f0a",
    OUT / "replay.jsonl": "efbb6ea886a3b263d1564526d2984c1749ec5f0f71c178abe7df2823d8dafc3e",
    OUT / "loss.jsonl": "49b6e87b875036ecd85fe3ea90908fa69e29d470c235687ab49c7c9094d4ee0f",
    HERE / "fresh.jsonl": "ed34e434ab4a8d07a1a9863f407fdc8ac0e10b9f6a1d7b249463556caf03bec8",
    HERE / "fresh.comparison.jsonl": "154ee2396de0381115d7e61f95e1a769d8e48deadee0d9c7c2bbff844b54b516",
    HERE / "reference.jsonl": "0f57c4474aee345d8eb8c1e8baa04382fa56c7832c4ae1f02d05e7481b9c4e5a",
    HERE / "fresh-audit.jsonl": "2c1692ee10f088f8681dc66d8d9cd6de9e96cb35f5c7dba7992eb8a6499d9066",
    HERE / "n-development.jsonl": "2d56a544356eda6feee4e69e0c004b53d3e593a650b3fe7fcc11a128b4780dfd",
    HERE / "n-second.jsonl": "7d13b42dcdcce7855e7da4c2c2da6b0ab71e7ad82c5118630c3c2b0dfd643307",
    HERE / "n-third.jsonl": "9ae5a5b74ed51fefe3d3c92b881717637dce39562543670938622a35819b2951",
    HERE / "n-contrasts.jsonl": "a083cdf38a1f7e69587962292a651786891a5e8134b06aaad4aa19649c479bd2",
    FROZEN / "reference.jsonl": "42ca7beb6e0cc8f4a6b8e4b462b2f394d724ac94942d2695983945b4508a67b5",
    FROZEN / "audit.jsonl": "72dec4b0d3356fa82553dada15b2ee854a85bbe0cc214640a1e78acede9d5153",
    OUT / "six.sha256": "89eb5b673013dd8e51444886174a2d8d6becc5833102948a58bcc8e45da28404",
    OUT / "coverage.jsonl": "d5ef6d3778e00fdfcad213c6c1344a83f631ac761714a791ae187e6264a270a6",
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def check_worker(info, *, extra=False):
    question = WORKER[-1].read_text()
    if extra:
        question = question.split("---\n")[1]
    require(
        info["profile"] == N
        and info["question"] == sha(question.encode())
        and info["torch"] == "2.14.1+rocm7.2"
        and info["transformers"] == "5.27.1"
        and info["gpu"] == "AMD Radeon 8060S Graphics"
        and info["dtype"] == "torch.bfloat16"
        and 0 < info["cold_s"] <= 120,
        "unexpected model, profile or startup",
    )


def same_observation(old, new):
    # The allocator high water mark depends on preceding cases in the current process.
    def stable(row):
        return {k: v for k, v in row.items() if k not in ("seconds", "health", "peak_bytes")}

    require(stable(old) == stable(new), "changed N evidence: " + old["png"])


def validate_base(ref, base, check):
    reconcile(ref, base, check)
    require(base["version"] == "STANDARD_ONLY/1.0/media-1", "wrong policy")
    require(0 < base["seconds"] <= 20 and max(base["health"]) <= 2, "N deadline")


def baseline():
    for path, digest in PINS.items():
        require(sha(path.read_bytes()) == digest, f"changed evidence {path.name}")
    require(profile() == N and identity() == VARIANT, "source drift")
    comparisons, stats = score("fresh", HERE / "fresh.jsonl")
    require(
        not stats["passed"] and lines(comparisons) == (HERE / "fresh.comparison.jsonl").read_text(),
        "fourth comparison changed",
    )
    require(stats == json.loads((HERE / "fresh.statistics.json").read_text()), "fourth summary drift")
    contrasts, _ = score("contrasts", HERE / "n-contrasts.jsonl")
    require(
        len(contrasts) == 12 and all(c["expected"] == c["v4"]["action"] for c in contrasts), "contrast action drift"
    )
    refs = read(FROZEN / "reference.jsonl")
    checks = read(FROZEN / "audit.jsonl")
    require(checks[:66] == read(HERE / "fresh-audit.jsonl"), "fourth audit changed")
    old = {}
    for name in ("fresh", "n-second", "n-third", "n-contrasts", "n-development"):
        info, *rows = read(HERE / (name + ".jsonl"))
        check_worker(info)
        old.update({row["png"]: row for row in rows})
    for ref, audit in zip(refs[:86], checks[:86], strict=True):
        validate_base(ref, old[ref["png"]], audit)
    for split in SPLITS:
        keys = [c["png"] for c in refs if c["split"] == split]
        require(keys == (FROZEN / (split + ".sha256")).read_text().splitlines(), "wrong input order")
    return old


def replay(old, path):
    disagreements = [c for c in read(HERE / "fresh.comparison.jsonl") if c["v4"]["action"] != c["expected"]]
    order = OUT / "six.sha256"
    require(
        [r["png"] for r in disagreements] == order.read_text().splitlines() and len(disagreements) == 6,
        "changed regression cohort",
    )
    info, *rows = read(path)
    check_worker(info)
    require(info["inputs"] == sha(order.read_bytes()), "wrong replay order")
    refs = {c["png"]: c for c in read(HERE / "reference.jsonl")}
    checks = {c["png"]: c for c in read(HERE / "fresh-audit.jsonl")}
    for case, row in zip(disagreements, rows, strict=True):
        key = case["png"]
        validate_base(refs[key], row, checks[key])
        same_observation(old[key], row)
    return rows


def validate_row(ref, audit, coverage, row):
    key = ref["png"]
    require("error" not in row and row["png"] == coverage["png"] == key, "wrong row")
    validate_base(ref, row["base"], audit)
    proposal, extra = coverage["proposal"], row["extra"]
    require((proposal is None) == (extra is None), "missing or unexpected call")
    if extra is not None:
        evidence(extra)
        require(all(extra[k] == v for k, v in proposal.items()), "changed crop")
        require(
            extra["label"] in {None, "text", "both", "person", "uncertain", "prohibited", "neither"}, "invalid label"
        )
        require(0 < extra["ask_s"] <= extra["call_s"] <= 20, "invalid added call")
    require(row["result"] == restrict(row["base"]["result"], extra), "changed action")
    require(len(row["health"]) == 2 and all(0 <= v <= 2 for v in row["health"]), "unhealthy extra worker")
    floor = row["base"]["seconds"] + row["detect_s"] + (extra["call_s"] if extra else 0)
    require(row["detect_s"] > 0 and floor - 0.00001 <= row["seconds"] <= 20, "invalid or incomplete time")


def collect(directory, old):
    headers, records = {}, []
    refs, checks, coverage = (
        read(p) for p in (FROZEN / "reference.jsonl", FROZEN / "audit.jsonl", OUT / "coverage.jsonl")
    )
    controls = list(zip(refs, checks, coverage, strict=True))
    for split in SPLITS:
        info, *rows = read(directory / (split + ".jsonl"))
        check_worker(info["base"])
        check_worker(info["extra"], extra=True)
        require(
            info["inputs"] == sha((FROZEN / (split + ".sha256")).read_bytes()) and info["profile"] == VARIANT,
            "manifest or variant mismatch",
        )
        require(max(info[k]["cold_s"] for k in ("base", "extra")) <= info["cold_s"] <= 120, "startup time")
        headers[split] = info
        group = [item for item in controls if item[0]["split"] == split]
        for (ref, audit, cov), row in zip(group, rows, strict=True):
            validate_row(ref, audit, cov, row)
            if "origin" in ref:
                same_observation(old[ref["png"]], row["base"])
            records.append((ref, cov, row))
    require(len(records) == len(refs), "missing rows")
    return headers, records
