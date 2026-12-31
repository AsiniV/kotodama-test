"""Development only. Measure the inventory question in isolation on known N auxiliary pixels."""

import sys
import time
from pathlib import Path

from PIL import Image


def send(folder):
    from tests.live.r043.geometry import auxiliary
    from tests.live.r044.v5.known import MAIN, data, require, sha
    from tests.live.r044.v5.live import decode

    for split in MAIN + ("contrasts",):
        for case, base in zip(*data(split)[:2], strict=True):
            if base["probe"] != "inventory":
                continue
            rgba = decode(folder, case["png"])
            pixels = auxiliary(Image.frombytes("RGBA", (512, 512), rgba)).tobytes()
            require(sha(pixels) == base["marks"]["rgb"], "inventory drift")
            sys.stdout.buffer.write(pixels)


def measure(root, question_file):
    sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
    from tests.live.r043.evaluate import record
    from tests.live.r044.v5.inspect_png import parse, sha
    from tests.live.r044.v5.worker import Engine, ask, torch

    question = Path(__file__).with_name(question_file).read_text()
    with torch.inference_mode():
        engine = Engine(root)
        engine.singleton = True
        record(**engine.info(), component=sha(question.encode()))
        while data := sys.stdin.buffer.read(512 * 512 * 3):
            start = time.monotonic()
            engine.check()
            rgb = Image.frombytes("RGB", (512, 512), data)
            engine.features.clear()
            evidence = ask(engine.proc, engine.model, engine.features, rgb, question)
            answer = evidence.pop("answer")
            label, code = parse("inventory", answer, evidence["complete"])
            record(
                **evidence,
                rgb=sha(data),
                label=label,
                code=code,
                bytes=len(answer.encode()),
                digest=sha(answer.encode()),
                seconds=time.monotonic() - start,
            )


if __name__ == "__main__":
    if sys.argv[1] == "send":
        send(Path(sys.argv[2]))
    else:
        measure(
            Path(sys.argv[2]),
            {
                "measure": "parts.txt",
                "inventory": "inventory.txt",
                "inset": "inset.txt",
                "prop": "prop.txt",
                "portrait": "portrait.txt",
                "face": "face.txt",
                "figure": "figure.txt",
            }[sys.argv[1]],
        )
