"""One private v5 engine, with a mandatory frozen inventory question on supported reconstructions."""

import json
import socket
import sys
import time
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from tests.live.r043.geometry import support
from tests.live.r043.structure import inspection
from tests.live.r044.v5.inspect_png import parse, sha
from tests.live.r044.v5.profile import identity
from tests.live.r044.v5.worker import Engine, ask, torch
from tests.live.r045.geometry import inspect, inventory, version


def examine(engine, data):
    # Plan without responses. The stock engine still makes every one of its calls.
    probe, _, _ = inspection(Image.frombytes("RGBA", (512, 512), data), support(data))
    trace = inspect(data, probe)
    row = engine.inspect(data)
    if row["probe"] != probe:
        raise ValueError("plan disagreement")
    if "proof" in trace:
        start = time.monotonic()
        engine.features.clear()
        engine.singleton = True
        image = inventory(data)
        receipt = ask(engine.proc, engine.model, engine.features, image, engine.questions["inventory"])
        raw = receipt.pop("answer")
        label, code = parse("inventory", raw, receipt["complete"])
        row["review"] = dict(
            receipt,
            rgb=sha(image.tobytes()),
            label=label,
            code=code,
            bytes=len(raw.encode()),
            digest=sha(raw.encode()),
            seconds=time.monotonic() - start,
        )
    return dict(row, geometry=trace)


@torch.inference_mode()
def run(root, sock):
    stamp = version()
    engine = Engine(root)

    def send(payload):
        sock.sendall(json.dumps(payload, separators=(",", ":"), allow_nan=False).encode() + b"\n")

    engine.check()
    send(dict(engine.info(), profile=identity(), local=stamp))
    with sock.makefile("rb") as stream:
        while command := stream.read(1):
            if version() != stamp:
                raise RuntimeError("changed profile")
            engine.check()
            if command == b"?":
                sock.sendall(b"+")
            elif command == b"I":
                send(examine(engine, stream.read(512 * 512 * 4)))
            else:
                raise ValueError("unexpected command")


if __name__ == "__main__":
    with socket.socket(fileno=int(sys.argv[2])) as connection:
        run(Path(sys.argv[1]), connection)
