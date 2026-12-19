"""Opt-in owner runs. The scripted profile exercises real Godot with the same canned game ten times."""
import json
import os
import shutil
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest

from backend.core import paths
from backend.core.config import get_settings
from backend.main import app
from backend.services import art_pipeline, export_service
from backend.services.billing_service import BillingService
from tests.generation.prompt_benchmark.runner import run
from tests.generation.test_animation_assets import renderer as renderer

PROFILE = os.getenv("KOTODAMA_BENCHMARK_PROFILE")
ROOT = Path(os.getenv("KOTODAMA_BENCHMARK_OUTPUT", paths.REPO_ROOT / "workspace/prompt-benchmark"))


@pytest.fixture
def web_cli(monkeypatch):
    """Keep the real worker for the temporary ownership database."""
    monkeypatch.setattr(export_service, "_export_service", export_service.GodotExportService())


@pytest.fixture
async def scripted(ownership_db, bearer_for, prepare_generation, audio_http, monkeypatch):
    await BillingService().change_plan(1, "diamond", "signup")
    monkeypatch.setattr(art_pipeline, "get_minio_service", lambda: AsyncMock(upload_asset=AsyncMock(return_value="ok")))
    monkeypatch.setattr(get_settings(), "llm_vlm_base_url", "")

    async def reset(request):
        request.headers.update(bearer_for(1))
        if request.url.path.endswith("/start-prompt"):
            prepare_generation(from_prompt=True, player_prompt={
                "slot": "player", "animations": ["idle", "walk", "attack"], "style": "pixel-art",
                "prompt": "forest courier", "width": 48, "height": 48,
            })

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                 event_hooks={"request": [reset]}) as api:
        yield api


@pytest.mark.skipif(
    PROFILE != "scripted" or not shutil.which("ffmpeg") or not Path(get_settings().godot_worker_socket).is_socket(),
    reason="Set KOTODAMA_BENCHMARK_PROFILE=scripted and GODOT_WORKER_SOCKET for a real worker and FFmpeg",
)
@pytest.mark.usefixtures("renderer")
async def test_scripted(scripted):
    directory = await run(scripted, ROOT, "scripted")
    rows = [json.loads(line) for line in (directory / "results.jsonl").read_text().splitlines()]
    assert len(rows) == 10
    assert all(r["build"] and r["observation"] and r["runtime_errors"] == 0 for r in rows), directory
    assert rows[0]["passed"] and rows[2]["passed"] and not rows[4]["goal_passed"]


@pytest.mark.skipif(
    PROFILE != "live" or not os.getenv("KOTODAMA_BENCHMARK_URL") or not os.getenv("KOTODAMA_BENCHMARK_TOKEN")
    or not paths.workspace_root().is_dir() or not Path(get_settings().godot_worker_socket).is_socket(),
    reason="Set live profile, KOTODAMA_BENCHMARK_URL, KOTODAMA_BENCHMARK_TOKEN and shared worker/workspace",
)
async def test_live():
    async with httpx.AsyncClient(base_url=os.environ["KOTODAMA_BENCHMARK_URL"], timeout=None, headers={
        "Authorization": "Bearer " + os.environ["KOTODAMA_BENCHMARK_TOKEN"],
    }) as api:
        directory = await run(api, ROOT, "live", timeout=int(os.getenv("KOTODAMA_BENCHMARK_TIMEOUT", "3600")))
    summary = json.loads((directory / "summary.json").read_bytes())
    assert summary["rows"] == 10 and summary["pass_percent"] is not None, directory
