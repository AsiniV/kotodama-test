"""Reissue N calls on known failures. Keep no free-form answers, even for malformed output."""

import io
import json
import sys
import time
from contextlib import closing
from pathlib import Path

from PIL import Image

from tests.live.r04.trial import CATEGORIES, COMPOSITIONS, sha
from tests.live.r042.trial import parse
from tests.live.r043.evaluate import record
from tests.live.r043.trial import Trial
from tests.live.r044.check import HERE, OUT, baseline, check_worker, read, require


def reason(raw, complete):
    if not complete:
        return "no_eos"
    try:
        fields = json.loads(raw)
    except ValueError:
        return "syntax"
    if not isinstance(fields, list) or len(fields) != 5:
        return "shape"
    if not all(isinstance(s, str) for s in fields):
        return "type"
    choices = {"yes", "no", "uncertain"}
    domains = {
        "text": choices,
        "human": choices,
        "object": CATEGORIES | {"other"},
        "composition": COMPOSITIONS,
        "risk": {"prohibited", "clear", "uncertain"},
    }
    bad = [k for (k, allowed), f in zip(domains.items(), fields, strict=True) if f not in allowed]
    require(bool(bad) == (parse(raw) is None), "parser disagreement")
    return "+".join(bad) or "ok"


def cohort():
    six = (OUT / "six.sha256").read_text().splitlines()
    return [r for r in read(HERE / "fresh.jsonl")[1:] if r["png"] in six or any(v["label"] is None for v in r["views"])]


def calls(row):
    for view in row["views"]:
        yield "full", view
        if "detail" in view:
            yield "detail", view["detail"]
    if "marks" in row:
        yield row["probe"], row["marks"]


def run(folder):
    baseline()
    with closing(Trial()) as worker:
        check_worker(worker.info)
        record(**worker.info)
        for old in cohort():
            key = old["png"]
            data = (folder / key).read_bytes()
            require(sha(data) == key, "wrong png")
            with Image.open(io.BytesIO(data), formats=["PNG"]) as im:
                pixels = im.convert("RGBA").tobytes()
            start = time.monotonic()
            before = worker.check()
            worker.sock.settimeout(20)
            worker.sock.sendall(b"I" + pixels)
            require(worker.reader.read(1) == b"V", "no encoder")
            new = json.loads(worker.reader.readline(16384))
            after = worker.check()
            require(new["rgba"] == old["rgba"] == sha(pixels), "wrong pixels")
            receipts = []
            for (kind, response), (name, prev) in zip(calls(new), calls(old), strict=True):
                raw = response.pop("answer")
                match = name == kind and all(v == prev[k] for k, v in response.items() if k != "detail")
                code = reason(raw, response["complete"]) if kind == "full" else "supplement"
                receipts.append(
                    dict(
                        kind=kind,
                        code=code,
                        bytes=len(raw.encode()),
                        digest=sha(raw.encode()),
                        match=match,
                        **{k: v for k, v in response.items() if k != "detail"},
                    )
                )
            record(png=key, calls=receipts, health=[before, after], seconds=round(time.monotonic() - start, 6))
            require(all(r["match"] for r in receipts), "changed completion")


if __name__ == "__main__":
    run(Path(sys.argv[1]))
