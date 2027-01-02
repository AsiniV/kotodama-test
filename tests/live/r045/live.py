"""Uncached real inference, with independent observer verification and no authorization path."""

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

from tests.live.r043.evaluate import record
from tests.live.r044.v5.inspect_png import sha
from tests.live.r044.v5.live import Local, decode
from tests.live.r044.v5.profile import check_header, identity
from tests.live.r044.v5.score import check_call
from tests.live.r045.geometry import decide, inspect, inventory, version


class Diagnostic(Local):
    """Retain the v5 observer, socket checks and stock decision. Isolate the extended worker."""

    def __init__(self):
        start = time.monotonic()
        self.version = identity()
        self.cache = {}
        self.sock, child = socket.socketpair()
        self.reader = self.sock.makefile("rb")
        with child:
            self.process = subprocess.Popen(
                [
                    os.environ["Q"],
                    "-I",
                    str(Path(__file__).with_name("worker.py")),
                    os.environ["M"],
                    str(child.fileno()),
                ],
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
            if self.info["local"] != version():
                raise ValueError("unexpected geometry profile")
        except BaseException:
            self.close()
            raise

    def measure(self, data):
        start = time.monotonic()
        row = self.inspect(data)
        trace = inspect(data, row["probe"])
        if trace != row["geometry"] or version() != self.info["local"]:
            raise ValueError("geometry drift")
        review = row.get("review")
        if review is not None:
            check_call("inventory", review)
            if review["rgb"] != sha(inventory(data).tobytes()):
                raise ValueError("inventory mismatch")
        decision = decide(row, trace, review)
        after = self.check()
        elapsed = time.monotonic() - start
        if elapsed > 20:
            raise TimeoutError
        return dict(row, local=decision, final_health=after, total_s=elapsed)


def collect(folder, order):
    from tests.live.r044.independent.audit import candidate

    candidate()
    keys = order.read_text().splitlines()
    if not keys or len(keys) != len(set(keys)):
        raise ValueError("bad order")
    with closing(Diagnostic()) as worker:
        record(**worker.info, inputs=sha(order.read_bytes()))
        for key in keys:
            try:
                record(png=key, **worker.measure(decode(folder, key)))
            except Exception as exc:
                record(png=key, status="technical", error=type(exc).__name__)
                raise


if __name__ == "__main__":
    collect(*map(Path, sys.argv[1:]))
