"""Fresh unlabelled ComfyUI traffic. Keep the original publication assertions intact."""

import json
from contextlib import closing

import pytest

from tests.generation.single_png_live import check_slot
from tests.live.r043.trial import Trial


class TransportTrial(Trial):
    def measure(self, *args):
        return super().measure(*args, source="comfyui")


@pytest.fixture(scope="module")
def transport():
    with closing(TransportTrial()) as diagnostic:
        print(json.dumps({"worker": diagnostic.info}), flush=True)
        yield diagnostic, set()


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
