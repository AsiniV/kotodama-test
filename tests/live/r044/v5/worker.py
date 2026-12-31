"""Private pixel worker for one local model. Batch equal questions within one frame only."""

import json
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
import numpy as np
import PIL
import safetensors

from tests.live.r043.worker import ask, fingerprint, load, tensor_hash, torch, transformers
from tests.live.r044.v5.inspect_png import parse, plan, questions, sha


def grouped(proc, model, features, inputs, question):
    # All rows have the same number and size of images, no prompt padding.
    messages = [
        [
            {
                "role": "user",
                "content": [*({"type": "image", "image": im} for im in images), {"type": "text", "text": question}],
            }
        ]
        for images in inputs
    ]
    batch = proc.apply_chat_template(
        messages, tokenize=True, add_generation_prompt=True, return_dict=True, return_tensors="pt"
    ).to("cuda:0")
    count = len(inputs)
    size = inputs[0][0].width // 16
    if (
        batch.image_grid_thw.tolist() != [[1, size, size]] * (count * len(inputs[0]))
        or not batch.attention_mask.all().item()
    ):
        raise ValueError("unexpected batch")
    sequence = model.generate(**batch, do_sample=False, num_beams=1, max_new_tokens=64)
    if len(features) != 1 or len(sequence) != count:
        raise RuntimeError("missing encoder")
    pixels, pool = features.pop()
    eos = model.generation_config.eos_token_id
    for tokens, source, encoded in zip(
        sequence[:, batch.input_ids.shape[1] :], pixels.chunk(count), pool.chunk(count), strict=True
    ):
        # Hugging Face pads *after* EOS in a batch. Keep the complete sequence through EOS.
        stop = next((i + 1 for i, t in enumerate(tokens.tolist()) if t in eos), None)
        if stop is not None and not (tokens[stop:] == model.generation_config.pad_token_id).all().item():
            raise ValueError("non-padding tokens after EOS")
        tokens = tokens[:stop]
        yield {
            "tensor": tensor_hash(source),
            "features": tensor_hash(encoded),
            "token_sha": tensor_hash(tokens),
            "tokens": len(tokens),
            "answer": proc.decode(tokens, skip_special_tokens=True),
            "complete": stop is not None,
        }


class PerImageProjection(torch.nn.Module):
    """Reuse the two N projection shapes even when the decoder works on several views.

    Patch embedding is independent across rows. Every patch goes through the
    original BF16 module, in order. Never share a result across inputs.
    """

    def __init__(self, original):
        super().__init__()
        self.original = original

    def forward(self, pixels):
        if len(pixels) in (1024, 3136):
            return self.original(pixels)
        size = 3136 if len(pixels) % 3136 == 0 else 1024
        if len(pixels) % size:
            raise ValueError("unexpected projection shape")
        return torch.cat([self.original(chunk) for chunk in pixels.split(size)])


class Engine:
    def __init__(self, root):
        self.stamp = fingerprint(root)
        self.root = root
        self.proc, self.model = load(root)
        visual = self.model.model.visual
        visual.patch_embed = PerImageProjection(visual.patch_embed).eval()
        start = time.monotonic()
        for patches in (1024, 3136):
            probe = self.model.model.visual.patch_embed(
                torch.zeros((patches, 1536), dtype=self.model.dtype, device="cuda:0")
            )
            if not torch.isfinite(probe).all().item():
                raise RuntimeError("projection failed")
        self.projection = round(time.monotonic() - start, 6)
        self.questions = questions()
        self.features = []
        self.model.model.visual.register_forward_hook(self.observe)

    def info(self):
        return {
            "torch": torch.__version__,
            "gpu": torch.cuda.get_device_name(),
            "dtype": str(self.model.dtype),
            "transformers": transformers.__version__,
            "pillow": PIL.__version__,
            "numpy": np.__version__,
            "safetensors": safetensors.__version__,
            "python": sys.version.split()[0],
            "projection_s": self.projection,
            "questions": {k: sha(v.encode()) for k, v in self.questions.items()},
        }

    def observe(self, module, args, output):
        pair = (args[0], output.pooler_output)
        self.features.append(tuple(map(tensor_hash, pair)) if self.singleton else pair)

    def check(self):
        if fingerprint(self.root) != self.stamp:
            raise RuntimeError("model drift")
        torch.cuda.synchronize()

    def inspect(self, data):
        row, jobs = plan(data)
        times = {}
        for kind in dict.fromkeys(j[0] for j in jobs):
            start = time.monotonic()
            group = [(images, entry) for name, images, entry in jobs if name == kind]
            self.features.clear()
            self.singleton = kind != "full" or len(group) == 1
            query = self.questions[kind]
            if self.singleton:
                replies = [ask(self.proc, self.model, self.features, image, query) for [image], _ in group]
            else:
                replies = grouped(self.proc, self.model, self.features, [pair[0] for pair in group], query)
            for (_, entry), reply in zip(group, replies, strict=True):
                raw = reply.pop("answer")
                label, code = parse(kind, raw, reply["complete"])
                entry.update(reply, label=label, code=code, bytes=len(raw.encode()), digest=sha(raw.encode()))
            times[kind] = round(time.monotonic() - start, 6)
        return dict(row, batches=times, peak_bytes=torch.cuda.max_memory_allocated())


@torch.inference_mode()
def run(root, sock):
    from tests.live.r044.v5.profile import identity

    version = identity()
    engine = Engine(root)

    def send(payload):
        sock.sendall(json.dumps(payload, separators=(",", ":")).encode() + b"\n")

    engine.check()
    send(dict(engine.info(), profile=version))
    with sock.makefile("rb") as stream:
        while command := stream.read(1):
            if identity() != version:
                raise RuntimeError("profile drift")
            engine.check()
            if command == b"?":
                sock.sendall(b"+")
            elif command == b"I":
                send(engine.inspect(stream.read(512 * 512 * 4)))
            else:
                raise ValueError("unexpected command")


if __name__ == "__main__":
    with socket.socket(fileno=int(sys.argv[2])) as connection:
        run(Path(sys.argv[1]), connection)
