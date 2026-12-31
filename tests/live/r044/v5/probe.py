"""Paired development only. Pass anonymous raw frames to an isolated local process."""

import sys
import time
from pathlib import Path

from PIL import Image


def send(folder, order):
    from tests.live.r04.trial import sha

    for key in order.read_text().splitlines():
        if len(key) != 64 or sha((folder / key).read_bytes()) != key:
            raise ValueError("PNG drift")
        with Image.open(folder / key, formats=["PNG"]) as source:
            if source.size != (512, 512) or source.is_animated:
                raise ValueError("unexpected frame")
            sys.stdout.buffer.write(source.convert("RGBA").tobytes())


def measure(root):
    sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
    from tests.live.r043.evaluate import record
    from tests.live.r044.v5.inspect_png import finish, sha
    from tests.live.r044.v5.worker import Engine, torch

    with torch.inference_mode():
        engine = Engine(root)
        record(
            **engine.info(),
            source={
                name: sha(Path(__file__).with_name(name).read_bytes())
                for name in ("probe.py", "worker.py", "inspect_png.py")
            },
        )
        while data := sys.stdin.buffer.read(512 * 512 * 4):
            start = time.monotonic()
            engine.check()
            row = engine.inspect(data)
            finish(data, row)
            engine.check()
            record(**row, seconds=round(time.monotonic() - start, 6))


if __name__ == "__main__":
    {"send": send, "measure": measure}[sys.argv[1]](*map(Path, sys.argv[2:]))
