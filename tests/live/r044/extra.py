"""Private pixel socket. One additional N detail call with the original strict parser."""

import json
import socket
import sys
import time
from pathlib import Path

from PIL import Image


def serve(root, sock):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from tests.live.r042.trial import parse_detail
    from tests.live.r043.trial import WORKER, profile
    from tests.live.r043.worker import ask, digest, fingerprint, load, tensor_hash, torch, transformers

    def send(**receipt):
        sock.sendall(json.dumps(receipt).encode() + b"\n")

    identity = profile()
    stamp = fingerprint(root)
    question = WORKER[-1].read_text().split("---\n")[1]
    with torch.inference_mode():
        proc, model = load(root)
        probe = model.model.visual.patch_embed(torch.zeros((1024, 1536), dtype=model.dtype, device="cuda:0"))
        if not torch.isfinite(probe).all().item():
            raise RuntimeError("patch projection failed")
        del probe
        features = []

        def observe(module, args, output):
            features.append((tensor_hash(args[0]), tensor_hash(output.pooler_output)))

        model.model.visual.register_forward_hook(observe)
        send(
            profile=identity,
            question=digest(question.encode()),
            gpu=torch.cuda.get_device_name(),
            torch=torch.__version__,
            transformers=transformers.__version__,
            dtype=str(model.dtype),
        )
        with sock.makefile("rb") as stream:
            while command := stream.read(1):
                if fingerprint(root) != stamp or profile() != identity:
                    raise RuntimeError("worker drift")
                if command == b"?":
                    torch.cuda.synchronize()
                    sock.sendall(b"+")
                    continue
                if command != b"I":
                    raise ValueError("unexpected command")
                raw = stream.read(512 * 512 * 3)
                crop = Image.frombytes("RGB", (512, 512), raw)
                features.clear()
                start = time.monotonic()
                evidence = ask(proc, model, features, crop, question)
                seconds = time.monotonic() - start
                answer = evidence.pop("answer")
                label = parse_detail(answer) if evidence["complete"] else None
                send(
                    rgb=digest(raw),
                    label=label,
                    ask_s=round(seconds, 6),
                    peak_bytes=torch.cuda.max_memory_allocated(),
                    **evidence,
                )


if __name__ == "__main__":
    with socket.socket(fileno=int(sys.argv[2])) as connection:
        serve(Path(sys.argv[1]), connection)
