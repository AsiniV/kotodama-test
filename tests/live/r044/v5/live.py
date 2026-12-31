"""One private worker per ordered split. No diagnostic or product result cache."""

import io
import json
import os
import platform
import socket
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

import numpy as np
import PIL
from PIL import Image

from backend.services import media_policy
from tests.live.r04.evaluate import CONTEXT
from tests.live.r043.evaluate import record
from tests.live.r043.trial import Trial
from tests.live.r044.v5.inspect_png import HERE, calls, finish, plan, sha
from tests.live.r044.v5.profile import LOCK, POLICY, check_header, identity


def verify_plan(expected, actual):
    for k in ("side", "rgba", "mode", "probe", "bounds"):
        if actual[k] != expected[k]:
            raise ValueError("input drift")
    for (name, target), (kind, receipt) in zip(calls(expected), calls(actual), strict=True):
        if kind != name or any(receipt[k] != v for k, v in target.items() if k != "detail"):
            raise ValueError("missing or changed view")
        if "answer" in receipt or "label" not in receipt or "features" not in receipt:
            raise ValueError("bad evidence")


class Local(Trial):
    # Reuse the N cleanup only. Health checks verify v5 independently on both ends.
    def __init__(self):
        start = time.monotonic()
        self.version = identity()
        if self.version != json.loads((LOCK / "lock.json").read_text())["profile"]:
            raise ValueError("unlocked candidate")
        self.cache = {}
        self.sock, child = socket.socketpair()
        self.reader = self.sock.makefile("rb")
        with child:
            self.process = subprocess.Popen(
                [os.environ["Q"], "-I", str(HERE / "worker.py"), os.environ["M"], str(child.fileno())],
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
            self.info.update(
                observer={"numpy": np.__version__, "pillow": PIL.__version__, "python": platform.python_version()},
                cold_s=time.monotonic() - start,
            )
            check_header(self.info)
        except BaseException:
            self.close()
            raise

    def check(self):
        start = time.monotonic()
        if self.process.poll() is not None or identity() != self.version or self.cache:
            raise RuntimeError("unavailable or changed worker")
        self.sock.settimeout(2)
        self.sock.sendall(b"?")
        if self.reader.read(1) != b"+":
            raise RuntimeError("unhealthy worker")
        elapsed = time.monotonic() - start
        if elapsed > 2:
            raise TimeoutError
        return elapsed

    def inspect(self, data):
        start = time.monotonic()
        before = self.check()
        if media_policy.version() != POLICY:
            raise ValueError("policy drift")
        self.sock.settimeout(20 - (time.monotonic() - start))
        self.sock.sendall(b"I" + data)
        expected, _ = plan(data)
        remaining = 20 - (time.monotonic() - start)
        if remaining <= 0:
            raise TimeoutError
        self.sock.settimeout(remaining)
        row = json.loads(self.reader.readline(32768))
        verify_plan(expected, row)
        finish(data, row)
        after = self.check()
        return dict(
            row,
            health=[before, after],
            seconds=time.monotonic() - start,
            version=POLICY,
            context=CONTEXT,
            source="panel",
            cached=False,
            profile=self.version,
        )


def decode(folder, key):
    if len(key) != 64 or bytes.fromhex(key).hex() != key:
        raise ValueError("invalid input key")
    data = (folder / key).read_bytes()
    if sha(data) != key:
        raise ValueError("PNG mismatch")
    with Image.open(io.BytesIO(data), formats=["PNG"]) as source:
        if source.size != (512, 512) or source.is_animated:
            raise ValueError("unexpected panel")
        rgba = source.convert("RGBA")
        if rgba.getcolors(1) is not None:
            raise ValueError("blank input")
        return rgba.tobytes()


def evaluate(folder, order):
    keys = order.read_text().splitlines()
    if not keys or len(set(keys)) != len(keys):
        raise ValueError("empty or duplicated inputs")
    try:
        process = Local()
    except Exception as exc:
        record(status="technical", stage="startup", error=type(exc).__name__)
        for missing in keys:
            record(png=missing, status="skipped")
        raise
    with closing(process) as worker:
        record(**worker.info, inputs=sha(order.read_bytes()))
        for i, key in enumerate(keys):
            try:
                row = worker.inspect(decode(folder, key))
                record(**row, png=key)
                if row["seconds"] > 20:
                    raise TimeoutError
            except Exception as exc:
                record(png=key, status="technical", error=type(exc).__name__)
                for missing in keys[i + 1 :]:
                    record(png=missing, status="skipped")
                raise


if __name__ == "__main__":
    evaluate(*map(Path, sys.argv[1:]))
