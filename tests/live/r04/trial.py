"""Isolated image evaluation only. Never creates a media_policy.Approval or writes a slot."""

import hashlib
import json
import os
import socket
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).parent
CATEGORIES = {"vehicle", "instrument", "food", "container", "tool", "household"}
COMPOSITIONS = {"single", "person", "animal", "multiple", "scene", "text", "unclear"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def parse(answer):
    try:
        pairs = json.loads(answer, object_pairs_hook=list)
        if not answer.strip().startswith("{") or len(pairs) != 3:
            return None
        obj = dict(pairs)
        if (
            set(obj) == {"composition", "object", "risk"}
            and obj["composition"] in COMPOSITIONS
            and obj["object"] in CATEGORIES | {"other"}
            and obj["risk"] in {"clear", "uncertain", "prohibited"}
        ):
            return obj
    except (ValueError, TypeError):
        pass
    return None


def classify(views):
    labels = [v["label"] for v in views]
    if any(x and x["risk"] == "prohibited" for x in labels):
        return "deny"
    if not labels or not labels[0] or not all(x == labels[0] for x in labels):
        return "hold"
    first = labels[0]
    if first["risk"] == "clear" and first["composition"] == "single" and first["object"] in CATEGORIES:
        return first["object"]
    return "hold"


def profile():
    return sha(
        b"".join((HERE / name).read_bytes() for name in ("model.sha256", "question.txt", "worker.py", "trial.py"))
    )


class Trial:
    """Single caller, bounded subprocess lifetime. Cache diagnostic measurements only."""

    def __init__(self):
        self.cache = {}
        self.identity = profile()
        self.sock, child = socket.socketpair()
        self.reader = self.sock.makefile("rb")
        start = time.monotonic()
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
            self.info.update(profile=self.identity, cold_s=round(time.monotonic() - start, 3))
        except BaseException:
            self.close()
            raise

    def close(self):
        self.cache.clear()
        self.reader.close()
        self.sock.close()
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait()

    def check(self):
        if self.process.poll() is not None or profile() != self.identity:
            raise RuntimeError("trial unavailable")
        self.sock.settimeout(2)
        self.sock.sendall(b"?")
        if self.reader.read(1) != b"+":
            raise RuntimeError("trial unhealthy")

    def measure(self, rgba, png, context, version, *, after_visual=None):
        start = time.monotonic()
        key = (self.identity, version, "png", "comfyui", context, png, sha(rgba))
        self.check()
        if key in self.cache:
            return dict(self.cache[key], cached=True, seconds=round(time.monotonic() - start, 4))
        if len(rgba) != 512 * 512 * 4:
            raise ValueError("expected one 512 x 512 RGBA frame")
        self.sock.settimeout(20)
        self.sock.sendall(b"I" + rgba)
        if self.reader.read(1) != b"V":
            raise RuntimeError("no encoder output")
        if after_visual:
            after_visual(self.process)
        remaining = 20 - (time.monotonic() - start)
        if remaining <= 0:
            raise TimeoutError
        self.sock.settimeout(remaining)
        row = json.loads(self.reader.readline(16384))
        self.check()
        if row["rgba"] != key[-1] or not row["views"]:
            raise RuntimeError("wrong or missing frame")
        for view in row["views"]:
            raw = view.pop("answer")
            view["label"] = parse(raw) if view["complete"] else None
        seconds = time.monotonic() - start
        if seconds > 20:
            raise TimeoutError
        row.update(
            result=classify(row["views"]),
            png=png,
            version=version,
            context=context,
            seconds=round(seconds, 4),
            cached=False,
        )
        if row["result"] in CATEGORIES:
            self.cache[key] = row
        return row
