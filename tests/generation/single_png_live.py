"""Explicit hardware diagnostic. A hold fails the case. No storage, animations or game."""

import io
import json
import secrets
import sys
from contextlib import closing
from hashlib import sha256

import httpx
import pytest
from PIL import Image

from backend.core.config import get_settings
from backend.schemas.agent_schemas import AssetPrompt
from backend.services import art_pipeline, generated_policy, media_policy
from tests.live.r04.trial import Trial


@pytest.fixture(scope="module")
def diagnostic():
    with closing(Trial()) as worker:
        print(json.dumps({"worker": worker.info}), flush=True)
        yield worker


@pytest.fixture(scope="module")
def observed_frames():
    return set()


@pytest.mark.parametrize(("subject", "background"), [
    ("a single turquoise enamel teapot with a brass handle and a small painted daisy", "cream"),
    ("a single folded indigo and orange paper sailboat with a green pennant", "ivory"),
], ids=["teapot", "sailboat"])
async def test_single_item(tmp_path, subject, background, observed_frames, diagnostic):
    await check_slot(tmp_path, subject, background, observed_frames, diagnostic)


async def check_slot(tmp_path, subject, background, observed_frames, diagnostic):
    settings = get_settings()
    if str(settings.comfyui_url) not in {"http://localhost:8188/", "http://127.0.0.1:8188/"}:
        pytest.fail("Use an isolated loopback ComfyUI on port 8188")
    assert settings.stable_diffusion_checkpoint == "sd_xl_base_1.0.safetensors"
    assert settings.sd_default_steps == 20
    prompt = AssetPrompt(slot="item", style="pixel-art",
                         prompt=f"Inventory icon of {subject}, pixel art, plain {background} background, centered")
    generated_policy.check([prompt], final=True)
    dest = tmp_path / "item.png"
    trace = {"policy": media_policy.version(), "calls": 0}
    captured = []

    async def observe(response):
        path = response.request.url.path
        if path == "/prompt":
            trace["post_status"] = response.status_code
            trace["post"] = sha256(response.request.content).hexdigest()
        elif path.startswith("/history/"):
            trace["history_status"] = response.status_code
        elif path == "/view":
            trace["view_status"] = response.status_code
            data = await response.aread()
            trace["view"] = sha256(data).hexdigest()
            with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
                assert image.size == (prompt.width, prompt.height)
                rgba = image.convert("RGBA")
                assert rgba.getcolors(maxcolors=1) is None
                trace["rgba"] = sha256(rgba.tobytes()).hexdigest()
                assert trace["rgba"] not in observed_frames
                observed_frames.add(trace["rgba"])

    def record(frame, event, result):
        # Observe the stock calls without replacing the reviewer or retaining pixels.
        if event == "call" and frame.f_code is media_policy.image.__code__:
            trace["input"] = sha256(frame.f_locals["data"]).hexdigest()
            trace["origin"] = frame.f_locals["origin"]
            trace["frames"] = frame.f_locals["frames"]
            context = {"metadata": frame.f_locals["metadata"], "frames": trace["frames"]}
            trace["context"] = sha256(json.dumps(context, sort_keys=True, allow_nan=False).encode()).hexdigest()
        if event == "return" and frame.f_code is media_policy._frame_allowed.__code__:
            trace["calls"] += 1
            captured.append(frame.f_locals["frame"].tobytes())
            trace["frame"] = sha256(captured[-1]).hexdigest()
            trace["allowed"] = result

    async with httpx.AsyncClient(base_url=str(settings.comfyui_url), timeout=art_pipeline._JOB_TIMEOUT,
                                 trust_env=False) as client:
        stats = (await client.get("system_stats")).raise_for_status().json()
        assert "8060S" in stats["devices"][0]["name"]
        assert stats["system"]["comfyui_version"] == "0.49.0"
        client.event_hooks["response"].append(observe)
        previous = sys.getprofile()
        sys.setprofile(record)
        try:
            await art_pipeline._render_slot(client, prompt, dest, secrets.randbits(63))
        except generated_policy.ContentHoldError:
            assert not dest.exists()
            trace["decision"] = "hold"
        else:
            trace["decision"] = "published"
            trace["published"] = sha256(dest.read_bytes()).hexdigest()
        finally:
            sys.setprofile(previous)
            print(json.dumps(trace, sort_keys=True), flush=True)

    assert trace["origin"] == "comfyui" and trace["frames"] == 1
    assert trace["view"] == trace["input"]
    assert trace["calls"] == 1 and trace["frame"] == trace["rgba"]
    # Observe the exact rejected or accepted frame after the real product decision.
    # This unvalidated model never participates in replacing the file.
    measurement = diagnostic.measure(captured[0], trace["input"], trace["context"], trace["policy"])
    print(json.dumps({"diagnostic": measurement}, sort_keys=True), flush=True)
    assert not measurement["cached"] and measurement["rgba"] == trace["frame"]
    assert trace["decision"] == "published" and trace["allowed"] is True
    assert trace["published"] == trace["view"]
