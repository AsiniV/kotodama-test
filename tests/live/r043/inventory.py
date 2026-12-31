"""Instrument one additional question on known data. No class, decision or score.

The input producer validates PNG, RGBA and every full-view reference.
The model is a separate process reading fixed-size pixels only.
"""

import json
import sys
import time
from pathlib import Path

from PIL import Image


def pixels(folder):
    from tests.live.r043.inputs import FIXED, HERE, audit, prior, read

    for split in FIXED:
        cases = prior(split)[0]
        checks = read(HERE / (split + "-audit.jsonl"))
        for case, check in zip(cases, checks, strict=True):
            if check["probe"] != "inventory":
                continue
            actual = json.loads(json.dumps(audit(folder, case)))
            if actual != check:
                raise ValueError("input drift")
            with Image.open(folder / case["png"]) as im:
                sys.stdout.buffer.write(im.convert("RGBA").tobytes())


def measure(root):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from tests.live.r043.geometry import parse_probe, support
    from tests.live.r043.structure import inspection
    from tests.live.r043.trial import WORKER, profile
    from tests.live.r043.worker import ask, digest, fingerprint, load, tensor_hash, torch

    def send(**receipt):
        print(json.dumps(receipt, separators=(",", ":")), flush=True)

    start = time.monotonic()
    question = WORKER[-1].read_text().split("---\n")[-1]
    identity = profile()
    stamp = fingerprint(root)
    with torch.inference_mode():
        proc, model = load(root)
        features = []

        def observe(module, args, output):
            features.append((tensor_hash(args[0]), tensor_hash(output.pooler_output)))

        model.model.visual.register_forward_hook(observe)
        send(
            component="inventory",
            profile=identity,
            question=digest(question.encode()),
            startup_s=round(time.monotonic() - start, 5),
        )
        while data := sys.stdin.buffer.read(512 * 512 * 4):
            start = time.monotonic()
            mode, rgb, _ = inspection(Image.frombytes("RGBA", (512, 512), data), support(data))
            if mode != "inventory" or profile() != identity or fingerprint(root) != stamp:
                raise ValueError("unexpected probe or profile change")
            features.clear()
            evidence = ask(proc, model, features, rgb, question)
            answer = evidence.pop("answer")
            label = parse_probe(mode, answer) if evidence["complete"] else None
            send(
                rgba=digest(data),
                rgb=digest(rgb.tobytes()),
                label=label,
                seconds=round(time.monotonic() - start, 5),
                **evidence,
            )


if __name__ == "__main__":
    {"pixels": pixels, "measure": measure}[sys.argv[1]](Path(sys.argv[2]))
