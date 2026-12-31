"""One separate fresh item. The original two-item gate retains its own denominator."""

from tests.generation.single_png_live import check_slot
from tests.generation.single_png_live import diagnostic as diagnostic_fixture

diagnostic = diagnostic_fixture


async def test_accordion(tmp_path, diagnostic):
    await check_slot(tmp_path, "a single accordion with red bellows and pearl keys", "ivory", set(), diagnostic)
