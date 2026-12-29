"""Opt-in Fedora run with local model, private API, isolated Godot and hardware WebGL."""

import os
import shutil
import tempfile
from functools import partial
from pathlib import Path

import httpx
import pytest

from backend.core import paths
from backend.core.config import get_settings
from backend.services.billing_service import BillingService
from tests.generation import ir3_web_live as web
from tests.generation.ir3_benchmark.browser import play
from tests.live import ir3_sfx

from .runner import run

web_cli = web.web_cli


@pytest.mark.skipif(not web.PORT, reason="Set KOTODAMA_IR3_PLANNER_PORT for a loopback model")
@pytest.mark.skipif(
    not Path(get_settings().godot_worker_socket).is_socket(),
    reason="Set GODOT_WORKER_SOCKET to an isolated Godot 4.3 X11 worker with Web templates",
)
@pytest.mark.skipif(
    not web.CHROMIUM or os.getenv("IR3_WEB_GPU") != "8060S", reason="Need Chromium and IR3_WEB_GPU=8060S"
)
@pytest.mark.skipif(not all(map(shutil.which, ("pactl", "parec"))), reason="Need pactl and parec for private PCM")
async def test_series(ownership_db, bearer_for, monkeypatch, tmp_path, memory_progress):
    root = Path(os.getenv("IR3_NOVEL_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-novel-inputs"))
    root.mkdir(exist_ok=True, parents=True)
    folder = Path(tempfile.mkdtemp(prefix="live-", dir=root))
    print(folder, flush=True)
    usage = []
    send = httpx.AsyncClient.send

    async def meter(client, request, **kwargs):
        response = await send(client, request, **kwargs)
        url = request.url
        if (url.host, url.port, url.path) == ("127.0.0.1", int(web.PORT), "/v1/chat/completions"):
            tokens = response.json().get("usage", {}) if response.is_success else {}
            usage.append((tokens.get("prompt_tokens", 0), tokens.get("completion_tokens", 0)))
        return response

    monkeypatch.setattr(httpx.AsyncClient, "send", meter)

    async def authenticate(request):
        request.headers.update(bearer_for(1))

    async with web.owner_session(ownership_db, bearer_for, monkeypatch, tmp_path, memory_progress) as session:
        chromium, args, api, _ = session
        api.event_hooks["request"].append(authenticate)
        await BillingService().change_plan(1, "diamond", "novel-inputs")
        with ir3_sfx.output_sink() as sink:
            browser = await chromium.launch(
                executable_path=web.CHROMIUM,
                args=[*args, "--autoplay-policy=user-gesture-required"],
                env=dict(os.environ, PULSE_SINK=sink),
                ignore_default_args=["--mute-audio"],
            )
            try:
                result = await run(api, folder, "live", partial(play, browser, sink), usage=usage)
            finally:
                await browser.close()
    print(result["series"], result["won"], "/ 5", result["negative"])
    for row in result["rows"]:
        assert row["failure"] not in {"missing", "duplicate"}
        assert row["cost"]["model_calls"] and row["error"] in (
            None,
            "HTTP 422",
            "HTTP 502",
            "PlanOnly",
            "GenerationFailed",
            "WebFailed",
            "Timeout",
        ), row
    assert result["negative"]["passed"] and result["negative"]["cost"]["model_calls"]
    assert result["price_pair_verified"]
