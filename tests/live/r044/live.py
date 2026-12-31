"""Measure unchanged N and the nested, additive path with fresh local inference."""

import io
import json
import os
import socket
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

from PIL import Image

from backend.services import media_policy
from tests.live.r04.evaluate import CONTEXT
from tests.live.r043.evaluate import record
from tests.live.r043.trial import WORKER, Trial, profile, sha
from tests.live.r044.strokes import restrict, select

HERE = Path(__file__).parent


def identity():
    files = [HERE / name for name in ("live.py", "extra.py", "strokes.py")]
    return sha(bytes.fromhex(profile()) + b"".join(bytes.fromhex(sha(p.read_bytes())) for p in files))


class Detail(Trial):
    """Reuse the N health protocol and cleanup with an isolated, pixel-only detail worker."""

    def __init__(self):
        self.identity = profile()
        self.cache = {}
        self.sock, child = socket.socketpair()
        self.reader = self.sock.makefile("rb")
        start = time.monotonic()
        with child:
            self.process = subprocess.Popen(
                [os.environ["Q"], "-I", str(HERE / "extra.py"), os.environ["M"], str(child.fileno())],
                pass_fds=(child.fileno(),),
                stdin=subprocess.DEVNULL,
                env=dict(
                    os.environ,
                    HF_HUB_OFFLINE="1",
                    HF_HUB_DISABLE_TELEMETRY="1",
                    ROCR_VISIBLE_DEVICES="1",
                    OMP_NUM_THREADS="4",
                    TOKENIZERS_PARALLELISM="false",
                ),
            )
        try:
            self.sock.settimeout(120)
            self.info = json.loads(self.reader.readline(4096))
            self.info.update(cold_s=round(time.monotonic() - start, 6))
            question = WORKER[-1].read_text().split("---\n")[1]
            if self.info["profile"] != self.identity or self.info["question"] != sha(question.encode()):
                raise ValueError("unexpected question or worker")
        except BaseException:
            self.close()
            raise

    def inspect(self, choice, deadline):
        if choice is None:
            return None
        start = time.monotonic()
        meta, image = choice
        raw = image.tobytes()
        if start >= deadline:
            raise TimeoutError
        self.sock.settimeout(deadline - start)
        self.sock.sendall(b"I" + raw)
        row = json.loads(self.reader.readline(4096))
        if row["rgb"] != sha(raw):
            raise ValueError("detail mismatch")
        return dict(row, **meta, call_s=round(time.monotonic() - start, 6))


def measure(trial, detail, rgba, key, stamp):
    version = media_policy.version()
    start = time.monotonic()
    if identity() != stamp or trial.cache:
        raise ValueError("profile drift or nonempty cache")
    before = detail.check()
    selection = time.monotonic()
    choice = select(rgba)
    detect = time.monotonic() - selection
    base = trial.measure(rgba.tobytes(), key, CONTEXT, version)
    trial.cache.clear()
    if base["cached"]:
        raise ValueError("cached observation")
    extra = detail.inspect(choice, start + 20)
    result = restrict(base["result"], extra)
    after = detail.check()
    if identity() != stamp:
        raise ValueError("profile changed")
    elapsed = time.monotonic() - start
    row = {
        "png": key,
        "base": base,
        "extra": extra,
        "result": result,
        "detect_s": round(detect, 6),
        "health": [before, after],
        "seconds": round(elapsed, 6),
    }
    record(**row)
    if elapsed > 20:
        raise TimeoutError


def evaluate(folder, order):
    keys = order.read_text().splitlines()
    if not keys or len(set(keys)) != len(keys):
        raise ValueError("empty or duplicated input")
    start = time.monotonic()
    stamp = identity()
    with closing(Trial()) as trial, closing(Detail()) as detail:
        cold = time.monotonic() - start
        record(inputs=sha(order.read_bytes()), profile=stamp, base=trial.info, extra=detail.info, cold_s=round(cold, 6))
        if cold > 120:
            raise TimeoutError
        for key in keys:
            try:
                if len(key) != 64 or bytes.fromhex(key).hex() != key:
                    raise ValueError("invalid input key")
                data = (folder / key).read_bytes()
                if sha(data) != key:
                    raise ValueError("PNG mismatch")
                with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
                    if image.size != (512, 512) or image.is_animated:
                        raise ValueError("invalid panel")
                    rgba = image.convert("RGBA")
                    if rgba.getcolors(1) is not None:
                        raise ValueError("blank input")
                measure(trial, detail, rgba, key, stamp)
            except Exception as exc:
                record(png=key, error=type(exc).__name__)
                raise


if __name__ == "__main__":
    evaluate(*map(Path, sys.argv[1:]))
