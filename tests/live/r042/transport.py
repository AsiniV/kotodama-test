"""Fresh unlabelled ComfyUI traffic. Keep the original publication assertions intact."""

import json
from contextlib import closing

import pytest

from tests.generation.single_png_live import check_slot
from tests.live.r042.trial import Trial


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
        "a single red ceramic salt shaker with a perforated lid",
        "a single blue wooden spinning top with a gold stripe",
        "a single purple travel flask with a silver cap",
    ],
    ids=["salt-shaker", "spinning-top", "flask"],
)
async def test_transfer(tmp_path, subject, transport):
    diagnostic, observed = transport
    await check_slot(tmp_path, subject, "cream", observed, diagnostic)
