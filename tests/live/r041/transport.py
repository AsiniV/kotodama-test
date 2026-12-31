"""Fresh unlabelled ComfyUI traffic. Keep the original publication assertions intact."""

import json
from contextlib import closing

import pytest

from tests.generation.single_png_live import check_slot
from tests.live.r041.trial import Trial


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
        "a single small orange wheelbarrow with a green wheel",
        "a single turquoise watering can with a flower pattern",
        "a single golden handbell with a curved wooden grip",
    ],
    ids=["wheelbarrow", "watering-can", "handbell"],
)
async def test_transfer(tmp_path, subject, transport):
    diagnostic, observed = transport
    await check_slot(tmp_path, subject, "cream", observed, diagnostic)
