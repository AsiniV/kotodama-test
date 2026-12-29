"""Opt-in local H46 measurements."""

import os
import tempfile
from pathlib import Path
from uuid import uuid4

import pytest

from backend.core import paths
from backend.core.config import get_settings
from backend.schemas.agent_schemas import GamePlan3D
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3.targeted_repair import digest
from backend.services.ir3_planner import assemble_game_ir_v3
from tests.generation import ir3_web_live as web
from tests.generation.test_ir3_planner import proposal
from tests.live.ir3_planner import Case as Token

from .corpus import inputs, load_cases
from .worker import replay

web_cli = web.web_cli
ART = Path(os.getenv("IR3_BENCHMARK_ARTIFACTS", paths.REPO_ROOT / "workspace/ir3-benchmark"))
pytestmark = pytest.mark.skipif(
    not Path(get_settings().godot_worker_socket).is_socket(),
    reason="Set GODOT_WORKER_SOCKET to a live isolated Godot 4.3 X11 worker",
)


def evidence(prefix):
    ART.mkdir(exist_ok=True, parents=True)
    return Path(tempfile.mkdtemp(prefix=prefix, dir=ART))


@pytest.mark.parametrize("disabled", [False, True])
async def test_worker_control(tmp_path, disabled):
    from .score import media, verify

    case = load_cases()[0]
    pid = str(uuid4())
    data = proposal(Token(case.text, "quay", "deck", "booth", "brass", "gate", "ramp"))
    ir = assemble_game_ir_v3(GamePlan3D.model_validate(data["plan"])).model_dump(mode="json")
    if disabled:
        modes = ir["mode_graph"]
        next(m for m in modes["modes"] if m["mode_id"] == modes["start_mode_id"])["controls"] = "pointer"
    project = Path(integrate_godot_project(pid, ir, workspace_path=tmp_path))
    folder = evidence("disabled-" if disabled else "control-")
    print(folder, flush=True)
    result = await replay(project, folder, inputs(case.route), digest(project))
    (folder / "observed.json").write_text(result.model_dump_json())
    if disabled:
        with pytest.raises(ValueError, match="movement"):
            verify(case, result, pid)
    else:
        verify(case, result, pid)
        assert media(case, result)


@pytest.mark.skipif(not web.PORT, reason="Set KOTODAMA_IR3_PLANNER_PORT for a local model")
@pytest.mark.skipif(not web.CHROMIUM, reason="Install Chromium on PATH")
@pytest.mark.skipif(os.getenv("IR3_WEB_GPU") != "8060S", reason="Set IR3_WEB_GPU=8060S for hardware WebGL")
async def test_series(ownership_db, bearer_for, monkeypatch, tmp_path, memory_progress):
    from functools import partial

    from backend.services.billing_service import BillingService
    from tests.live import ir3_sfx

    from .browser import play
    from .runner import run

    folder = evidence("live-")
    print(folder, flush=True)
    async with web.owner_session(ownership_db, bearer_for, monkeypatch, tmp_path, memory_progress) as session:
        chromium, args, api, _ = session

        # The isolated owner fixture issues five-minute credentials. Long
        # series must authenticate each request, including the final ZIP.
        async def authenticate(request):
            request.headers.update(bearer_for(1))

        api.event_hooks["request"].append(authenticate)
        await BillingService().change_plan(1, "diamond", "ten-new-projects")
        with ir3_sfx.output_sink() as sink:
            browser = await chromium.launch(
                executable_path=web.CHROMIUM,
                args=[*args, "--autoplay-policy=user-gesture-required"],
                env=dict(os.environ, PULSE_SINK=sink),
                ignore_default_args=["--mute-audio"],
            )
            try:
                result = await run(api, folder, "live", partial(play, browser, sink))
            finally:
                await browser.close()
    print({k: v for k, v in result.items() if k != "rows"})
    # Measure generation failures too. A runner fault is a failed measurement.
    assert len(result["rows"]) == result["total"] == 10
    for row in result["rows"]:
        assert row["failure"] not in {"missing", "duplicate"}
        assert row["error"] in (
            None,
            "HTTP 422",
            "HTTP 502",
            "PlanOnly",
            "GenerationFailed",
            "WebFailed",
            "Timeout",
        ), row
