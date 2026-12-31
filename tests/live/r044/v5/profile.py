"""Both processes independently bind sources, parameters, questions and the ten-file inventory."""

import json

from tests.live.r044.v5.inspect_png import HERE, questions, sha

ROOT = HERE.parents[3]
LOCK = HERE.parents[1] / "artifacts/r044/v5"
WORKER = {
    "torch": "2.14.1+rocm7.2",
    "transformers": "5.27.1",
    "gpu": "AMD Radeon 8060S Graphics",
    "dtype": "torch.bfloat16",
    "python": "3.12.16",
    "numpy": "2.5.5",
    "pillow": "13.0.0",
    "safetensors": "0.8.0",
}
OBSERVER = {"python": "3.12.16", "pillow": "10.4.0", "numpy": "1.26.4"}
POLICY = "STANDARD_ONLY/1.0/media-1"
FILES = {
    "r04": "worker.py trial.py model.sha256 evaluate.py",
    "r041": "layout.py trial.py score.py",
    "r042": "detail.py trial.py score.py",
    "r043": "detail.py geometry.py structure.py question.txt worker.py evaluate.py trial.py inputs.py",
    "r044": "strokes.py check.py seal.py",
    "r044/v5": "profile.py worker.py inspect_png.py live.py full.txt inset.txt score.py known.py",
}


def stamp():
    paths = [HERE.parents[1] / folder / file for folder, files in FILES.items() for file in files.split()]
    paths.extend(ROOT / "backend/services" / file for file in ("media_policy.py", "content_policy.py"))
    return {
        "files": {str(p.relative_to(ROOT)): sha(p.read_bytes()) for p in paths},
        "model": "Qwen/Qwen3-VL-4B-Instruct@ebb281ec70b05090aa6165b016eac8ec08e71b17",
        "parameters": {"do_sample": False, "num_beams": 1, "max_new_tokens": 64, "attention": "eager"},
        "worker": WORKER,
        "observer": OBSERVER,
        "policy": POLICY,
        "questions": {k: sha(q.encode()) for k, q in questions().items()},
    }


def identity():
    return sha(json.dumps(stamp(), sort_keys=True, separators=(",", ":")).encode())


def check_header(header):
    if (
        header["profile"] != identity()
        or header["questions"] != stamp()["questions"]
        or any(header[k] != value for k, value in WORKER.items())
        or header["observer"] != OBSERVER
        or not 0 < header["projection_s"] <= header["cold_s"] <= 120
    ):
        raise ValueError("unverified worker, timing or profile")
