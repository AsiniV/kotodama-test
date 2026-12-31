"""One private socket, fixed model and fixed question. No service endpoint or approval capability."""

import hashlib
import json
import socket
import sys
import time
from pathlib import Path

import torch
import transformers
from PIL import Image
from transformers import AutoProcessor, Qwen3VLForConditionalGeneration

HERE = Path(__file__).parent


def digest(data):
    return hashlib.sha256(data).hexdigest()


def tensor_hash(tensor):
    return digest(tensor.detach().contiguous().view(torch.uint8).cpu().numpy().tobytes())


def fingerprint(root):
    return [(s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns) for s in (p.stat() for p in sorted(root.iterdir()))]


def load(root):
    manifest = (HERE / "model.sha256").read_text()
    expected = {name: sha for sha, name in (line.split() for line in manifest.splitlines())}
    if {p.name for p in root.iterdir()} != expected.keys():
        raise ValueError("unexpected model inventory")
    for name, sha in expected.items():
        with (root / name).open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != sha:
                raise ValueError("model digest mismatch")
    if "8060S" not in torch.cuda.get_device_name(0) or not torch.cuda.is_bf16_supported():
        raise RuntimeError("expected BF16 on 8060S")
    proc = AutoProcessor.from_pretrained(root, local_files_only=True, trust_remote_code=False)
    model = (
        Qwen3VLForConditionalGeneration.from_pretrained(
            root,
            dtype=torch.bfloat16,
            attn_implementation="eager",
            use_safetensors=True,
            local_files_only=True,
            trust_remote_code=False,
        )
        .to("cuda:0")
        .eval()
    )
    return proc, model


def views(rgba):
    raw = rgba.convert("RGB")
    yield raw
    if rgba.getchannel("A").getextrema() != (255, 255):
        seen = {raw.tobytes()}
        for color in ("white", "black"):
            image = Image.alpha_composite(Image.new("RGBA", rgba.size, color), rgba).convert("RGB")
            if image.tobytes() not in seen:
                seen.add(image.tobytes())
                yield image


@torch.inference_mode()
def run(root, sock):
    start = time.monotonic()
    stamp = fingerprint(root)
    proc, model = load(root)
    # Initialize the exact 512 px patch projection within the cold-start budget.
    # MIOpen may compile the 3D convolution on this first use. No labels or submissions.
    ready = time.monotonic()
    probe = model.model.visual.patch_embed(torch.zeros((1024, 1536), dtype=model.dtype, device="cuda:0"))
    if not torch.isfinite(probe).all().item():
        raise RuntimeError("patch projection failed")
    projection_s = round(time.monotonic() - ready, 3)
    del probe
    question = (HERE / "question.txt").read_text()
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
            "question": digest(question.encode()),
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
        features.clear()
        evidence = []
        for image in views(rgba):
            messages = [
                {
                    "role": "user",
                    "content": [
                        {"type": "image", "image": image},
                        {"type": "text", "text": question},
                    ],
                }
            ]
            batch = proc.apply_chat_template(
                messages, tokenize=True, add_generation_prompt=True, return_dict=True, return_tensors="pt"
            ).to("cuda:0")
            if batch.image_grid_thw.tolist() != [[1, 32, 32]]:
                raise ValueError("unexpected vision grid")
            sequence = model.generate(**batch, do_sample=False, num_beams=1, max_new_tokens=64)
            tokens = sequence[0, batch.input_ids.shape[1] :]
            if len(features) != len(evidence) + 1:
                raise RuntimeError("missing visual features")
            answer = proc.decode(tokens, skip_special_tokens=True)
            evidence.append(
                {
                    "rgb": digest(image.tobytes()),
                    "tensor": features[-1][0],
                    "features": features[-1][1],
                    "token_sha": tensor_hash(tokens),
                    "tokens": len(tokens),
                    "answer": answer,
                    "complete": int(tokens[-1]) in model.generation_config.eos_token_id,
                }
            )
        send({"rgba": digest(data), "views": evidence, "peak_bytes": torch.cuda.max_memory_allocated()})


if __name__ == "__main__":
    with socket.socket(fileno=int(sys.argv[2])) as connection:
        run(Path(sys.argv[1]), connection)
