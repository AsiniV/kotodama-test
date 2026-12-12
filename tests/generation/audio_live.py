"""Decode the actual Godot project copies produced by POST /start."""
import hashlib
import os
import shutil
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from backend.schemas.agent_schemas import PlaytestReport

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="FFmpeg is required for encoding and decoding")


async def check_build(start_generation):
    state = await start_generation(AsyncMock(return_value=PlaytestReport(success=True, stability_score=95)))
    assert state["success"], state.get("error_message")
    project = Path(state["godot_project_path"])
    requests = state["game_ir"]["audio_requests"]
    assert {req["type"] for req in requests} == {"bgm", "sfx"}
    for req in requests:
        music = req["type"] == "bgm"
        folder, suffix = ("music", "ogg") if music else ("audio", "wav")
        filename = f"{req['id']}.{suffix}"
        path = project / "assets" / folder / filename
        assert path.read_bytes() == (project.parent / "assets/audio" / filename).read_bytes()
        pcm = subprocess.check_output([
            "ffmpeg", "-v", "error", "-xerror", "-f", suffix, "-i", str(path),
            "-map", "0:a:0", "-ar", "16000", "-ac", "1", "-f", "s16le", "pipe:1",
        ], timeout=60)
        seconds = len(pcm) / 32000
        assert seconds == pytest.approx(req["duration_sec"], abs=0.1)
        assert any(pcm), "silent audio"
        print(f"{path.relative_to(project)}: {path.stat().st_size} bytes, decoded {seconds:.3f}s, "
              f"sha256={hashlib.sha256(path.read_bytes()).hexdigest()}")


async def test_ffmpeg_with_mock_http(start_generation, audio_http):
    print("Mock HTTP, real FFmpeg")
    await check_build(start_generation)


@pytest.mark.skipif(
    not (os.getenv("ACE_STEP_BASE_URL") and os.getenv("STABLE_AUDIO_SFX_URL")),
    reason="Set ACE_STEP_BASE_URL and STABLE_AUDIO_SFX_URL to running local ACE-Step and Stable Audio services",
)
async def test_local_services_and_ffmpeg(start_generation, audio_storage):
    print("Local ACE-Step and Stable Audio, real FFmpeg")
    await check_build(start_generation)
