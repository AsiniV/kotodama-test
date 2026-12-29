"""Held-out H47 data. Nothing here belongs to the planner or to the game project."""

import json
from pathlib import Path

from backend.schemas.api_schemas import PromptStartRequest
from backend.services.prompt_start import requests_3d
from tests.generation.ir3_benchmark.corpus import Case, inputs, sha

ROOT = Path(__file__).parent
PINS = {
    "prompts.json": "c35b52231fa4a43ebdef877c45d798212ef295ba3b7bdbca78225d4795a2104a",
    "goals.json": "ebccd5944bc94412794790db33feb2300fa1f93b945448b636d5d57ff26c3606",
    "negative.json": "96e4c2a01fde97e81d5c02fadec4ad9750fd966852cb539ab8a426e590fbcbe2",
}
IDS = tuple(f"novel-{n:02}" for n in range(1, 6))


def load():
    files = {}
    for name, pin in PINS.items():
        raw = (ROOT / name).read_bytes()
        if sha(raw) != pin:
            raise ValueError(f"Changed H47 input: {name}")
        files[name] = json.loads(raw)
    prompts, goals, probe = files["prompts.json"], files["goals.json"], files["negative.json"]
    if tuple(prompts) != IDS or tuple(g["id"] for g in goals) != IDS:
        raise ValueError("Expected five independent starts")
    texts = {*prompts.values(), probe["text"]}
    if len(texts) != 6 or not all(requests_3d(PromptStartRequest(text_description=t).text_description) for t in texts):
        raise ValueError("Expected distinct 3D inputs")
    cases = [Case(text=prompts[g["id"]], **g) for g in goals]
    for case in cases:
        indices = [p.at for p in case.steps]
        if indices != sorted(set(indices)) or indices[0] or indices[-1] != len(inputs(case.route).route):
            raise ValueError("Incomplete checkpoints")
    return cases, probe
