"""Private scaled-input diagnostic. No network service and no approval capability."""

import json
import socket
import sys
import time
from pathlib import Path

import torch
import transformers
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
from tests.live.r04.worker import digest, fingerprint, load, tensor_hash, views  # noqa: E402
from tests.live.r041.layout import input_side  # noqa: E402
from tests.live.r043.detail import magnify, proposal  # noqa: E402
from tests.live.r043.geometry import support  # noqa: E402
from tests.live.r043.structure import inspection  # noqa: E402


def ask(proc, model, features, image, question):
    content = [{"type": "image", "image": image}, {"type": "text", "text": question}]
    batch = proc.apply_chat_template(
        [{"role": "user", "content": content}],
        tokenize=True,
        add_generation_prompt=True,
        return_dict=True,
        return_tensors="pt",
    ).to("cuda:0")
    grid = image.width // 16
    if batch.image_grid_thw.tolist() != [[1, grid, grid]]:
        raise ValueError("unexpected vision grid")
    count = len(features)
    sequence = model.generate(**batch, do_sample=False, num_beams=1, max_new_tokens=64)
    tokens = sequence[0, batch.input_ids.shape[1] :]
    if len(features) != count + 1:
        raise RuntimeError("missing visual features")
    return {
        "tensor": features[-1][0],
        "features": features[-1][1],
        "token_sha": tensor_hash(tokens),
        "tokens": len(tokens),
        "answer": proc.decode(tokens, skip_special_tokens=True),
        "complete": int(tokens[-1]) in model.generation_config.eos_token_id,
    }


@torch.inference_mode()
def run(root, sock):
    start = time.monotonic()
    stamp = fingerprint(root)
    proc, model = load(root)
    ready = time.monotonic()
    for patches in (1024, 3136):
        probe = model.model.visual.patch_embed(torch.zeros((patches, 1536), dtype=model.dtype, device="cuda:0"))
        if not torch.isfinite(probe).all().item():
            raise RuntimeError("patch projection failed")
    projection_s = round(time.monotonic() - ready, 3)
    del probe
    questions = (HERE / "question.txt").read_text()
    full, closeup, marks, part, inventory = questions.split("---\n")
    supplement = {"marks": marks, "part": part, "inventory": inventory}
    features = []

    def observe(module, args, output):
        features.append((tensor_hash(args[0]), tensor_hash(output.pooler_output)))
        if len(features) == 1:
            sock.sendall(b"V")

    def send(payload):
        sock.sendall(json.dumps(payload).encode() + b"\n")

    model.model.visual.register_forward_hook(observe)
    send(
        {
            "projection_s": projection_s,
            "startup_s": round(time.monotonic() - start, 3),
            "torch": torch.__version__,
            "gpu": torch.cuda.get_device_name(),
            "transformers": transformers.__version__,
            "dtype": str(model.dtype),
            "question": digest(questions.encode()),
        }
    )
    stream = sock.makefile("rb")
    while command := stream.read(1):
        if fingerprint(root) != stamp:
            raise RuntimeError("model files changed")
        if command == b"?":
            torch.cuda.synchronize()
            sock.sendall(b"+")
            continue
        if command != b"I":
            raise ValueError("bad operation")
        data = stream.read(512 * 512 * 4)
        rgba = Image.frombytes("RGBA", (512, 512), data)
        probe, context, box = inspection(rgba, support(data))
        features.clear()
        evidence = []
        side = input_side(data)
        for image in views(rgba):
            expanded = image.resize((side, side), Image.Resampling.NEAREST)
            evidence.append(
                {
                    "rgb": digest(image.tobytes()),
                    "expanded": digest(expanded.tobytes()),
                    **ask(proc, model, features, expanded, full),
                }
            )
            bounds = proposal(image)
            if bounds:
                crop = magnify(image, bounds)
                evidence[-1]["detail"] = {
                    "rgb": digest(crop.tobytes()),
                    "bounds": bounds,
                    **ask(proc, model, features, crop, closeup),
                }
        extra = {"probe": probe, "bounds": box}
        if context is not None:
            extra["marks"] = {
                "rgb": digest(context.tobytes()),
                **ask(proc, model, features, context, supplement[probe]),
            }
        send(
            {
                **extra,
                "rgba": digest(data),
                "side": side,
                "views": evidence,
                "peak_bytes": torch.cuda.max_memory_allocated(),
            }
        )


if __name__ == "__main__":
    with socket.socket(fileno=int(sys.argv[2])) as connection:
        run(Path(sys.argv[1]), connection)
