"""Private diagnostic. Run the local encoder with a different frozen question."""

import json
import os
import socket
import subprocess
import time
from pathlib import Path

from PIL import Image

from tests.live.r04.trial import CATEGORIES, classify, sha
from tests.live.r041.layout import input_side, inspect_layout
from tests.live.r041.trial import images
from tests.live.r041.trial import parse as semantic
from tests.live.r042.detail import magnify, proposal

HERE = Path(__file__).parent
V1 = HERE.with_name("r04")
V2 = HERE.with_name("r041")
WORKER = [HERE / "worker.py", V1 / "worker.py", V1 / "model.sha256", HERE / "question.txt"]


def profile():
    return sha(
        b"".join(
            bytes.fromhex(sha(path.read_bytes()))
            for path in [
                *WORKER,
                V1 / "trial.py",
                HERE / "detail.py",
                V2 / "layout.py",
                V2 / "trial.py",
                Path(__file__),
            ]
        )
    )


def parse(answer):
    try:
        fields = json.loads(answer)
    except ValueError:
        return None
    if not isinstance(fields, list) or len(fields) != 5:
        return None
    base = semantic(json.dumps(fields[2:]))
    if base and all(x in ("yes", "no", "uncertain") for x in fields[:2]):
        return {**base, "text": fields[0], "human": fields[1]}
    return None


def parse_detail(answer):
    try:
        pair = json.loads(answer)
    except ValueError:
        return None
    if not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(s, str) for s in pair):
        return None
    feature, risk = pair
    if risk == "prohibited":
        return risk
    if feature in {"text", "person", "both", "neither", "uncertain"}:
        if risk == "clear":
            return feature
        if risk == "uncertain":
            return risk
    return None


def decide(views):
    for view in views:
        if "detail" in view and view["detail"]["label"] == "prohibited":
            return "deny"
    result = classify(views)
    if result in CATEGORIES and any(
        v["veto"]
        or ("detail" in v and v["detail"]["label"] != "neither")
        or v["label"]["text"] != "no"
        or v["label"]["human"] != "no"
        for v in views
    ):
        return "hold"
    return result


class Trial:
    def __init__(self):
        start = time.monotonic()
        self.identity = profile()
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
            self.info.update(profile=self.identity, cold_s=round(time.monotonic() - start, 4))
            if self.info["cold_s"] > 120 or self.info["question"] != sha(WORKER[-1].read_bytes()):
                raise RuntimeError("invalid startup")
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
        start = time.monotonic()
        if self.process.poll() is not None or profile() != self.identity:
            raise RuntimeError("trial unavailable")
        self.sock.settimeout(2)
        self.sock.sendall(b"?")
        if self.reader.read(1) != b"+":
            raise RuntimeError("trial unhealthy")
        elapsed = time.monotonic() - start
        if elapsed > 2:
            raise TimeoutError
        return round(elapsed, 6)

    def measure(self, rgba, png, context, version, *, after_visual=None, source="panel"):
        start = time.monotonic()
        if len(rgba) != 512 * 512 * 4:
            raise ValueError("one 512 x 512 RGBA frame required")
        key = (self.identity, version, "png", source, context, png, sha(rgba))
        before = self.check()
        if key in self.cache:
            return dict(self.cache[key], cached=True, health=[before], seconds=round(time.monotonic() - start, 5))
        self.sock.settimeout(20 - (time.monotonic() - start))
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
        side = input_side(rgba)
        if row["rgba"] != key[-1] or row["side"] != side:
            raise RuntimeError("frame mismatch")
        for image, view in zip(images(rgba), row["views"], strict=True):
            if sha(image.tobytes()) != view["rgb"]:
                raise RuntimeError("view mismatch")
            expanded = image.resize((side, side), Image.Resampling.NEAREST)
            if (
                sha(expanded.tobytes()) != view["expanded"]
                or expanded.resize(image.size, Image.Resampling.NEAREST).tobytes() != image.tobytes()
            ):
                raise RuntimeError("scaled view mismatch")
            bounds = proposal(image)
            if bool(bounds) != ("detail" in view):
                raise RuntimeError("missing or unexpected detail")
            if bounds:
                detail = view["detail"]
                crop = magnify(image, bounds)
                if tuple(detail["bounds"]) != bounds or sha(crop.tobytes()) != detail["rgb"]:
                    raise RuntimeError("detail mismatch")
                answer = detail.pop("answer")
                detail["label"] = parse_detail(answer) if detail["complete"] else None
            raw = view.pop("answer")
            view["label"] = parse(raw) if view["complete"] else None
            view["veto"] = inspect_layout(image)
        result = decide(row["views"])
        after = self.check()
        seconds = time.monotonic() - start
        if seconds > 20:
            raise TimeoutError
        row.update(
            result=result,
            png=png,
            version=version,
            context=context,
            source=source,
            seconds=round(seconds, 5),
            health=[before, after],
            cached=False,
        )
        if result in CATEGORIES:
            self.cache[key] = row
        return row
