"""Fresh unlabelled ComfyUI outputs. Keep the existing product publication assertion."""

import json
import os
from contextlib import closing
from pathlib import Path

import pytest
from PIL import Image

from backend.services import media_policy
from tests.generation.single_png_live import check_slot
from tests.live.r044.independent.audit import candidate
from tests.live.r044.v5.inspect_png import sha
from tests.live.r044.v5.live import Local
from tests.live.r044.v5.profile import POLICY


class Transport:
    def __init__(self, worker, output):
        self.worker = worker
        self.output = output
        self.seen = set()
        assert output.is_dir() and not list(output.rglob("*.png"))

    def measure(self, rgba, png, context, version):
        # The private directory starts empty. Require exactly one additional SaveImage file.
        (path,) = set(self.output.rglob("*.png")) - self.seen
        self.seen.add(path)
        saved = sha(path.read_bytes())
        assert saved == png and version == POLICY
        with Image.open(path, formats=["PNG"]) as image:
            assert image.size == (512, 512) and not image.is_animated
            image.load()
            prompt = json.loads(image.text["prompt"])
            assert prompt["9"]["class_type"] == "SaveImage"
            seed = prompt["3"]["inputs"]["seed"]
            assert type(seed) is int and 0 <= seed < 2**63
            assert image.convert("RGBA").tobytes() == rgba
        row = self.worker.inspect(rgba)
        assert row["seconds"] <= 20 and row["rgba"] == sha(rgba) and not row["cached"]
        return dict(row, source="comfyui", context=context, png=png, save_image=saved, seed_sha=sha(str(seed).encode()))


@pytest.fixture(scope="module")
def transport():
    candidate()
    original = set(media_policy._approved)
    with closing(Local()) as worker:
        print(json.dumps({"worker": worker.info}), flush=True)
        yield Transport(worker, Path(os.environ["P"]) / "output"), set()
    assert worker.process.poll() is not None and original == set(media_policy._approved)
    print(json.dumps({"reaped": True, "product_cache_unchanged": True}), flush=True)


@pytest.mark.parametrize(
    "subject",
    [
        "a single carved olive wood serving spoon",
        "a single emerald green compass with a brass rim",
        "a single copper diving helmet with a round glass window",
    ],
    ids=["spoon", "compass", "helmet"],
)
async def test_transfer(tmp_path, subject, transport):
    diagnostic, observed = transport
    await check_slot(tmp_path, subject, "cream", observed, diagnostic)
