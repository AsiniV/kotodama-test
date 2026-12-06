"""Audio inference is mocked at the HTTP transport. FFmpeg encodes real audio."""
import asyncio
import io
import json
import struct
import subprocess
import wave
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from backend.core.config import get_settings
from backend.schemas.agent_schemas import AudioRequest
from backend.services import audio_generator as audio
from backend.services import minio_service


def tone_wav(seconds):
    output = io.BytesIO()
    with wave.open(output, "wb") as track:
        track.setparams((1, 1, 8000, 0, "NONE", "not compressed"))
        track.writeframes(bytes([128, 160, 192, 160, 128, 96, 64, 96]) * (1000 * seconds))
    return output.getvalue()


@pytest.fixture
def mock_http(monkeypatch):
    monkeypatch.setenv("ACE_STEP_BASE_URL", "http://music.test/ace/")
    monkeypatch.setenv("STABLE_AUDIO_SFX_URL", "http://effects.test/custom/generate")
    get_settings.cache_clear()

    def install(handler):
        client = partial(httpx.Client, transport=httpx.MockTransport(handler))
        monkeypatch.setattr(audio.httpx, "Client", client)

    yield install
    get_settings.cache_clear()


def ace_response(data):
    return httpx.Response(200, json={"code": 200, "data": data, "error": None})


def test_engine_is_lazy(monkeypatch):
    monkeypatch.setattr(audio, "_audio_engine", None)
    monkeypatch.setattr(audio.httpx, "Client", Mock(side_effect=AssertionError("unexpected HTTP client")))
    engine = audio.get_audio_engine()
    assert isinstance(engine, audio.LocalAudioEngine)
    assert audio.get_audio_engine() is engine


@pytest.mark.parametrize("loop,duration,backend_seconds", [(False, 12, 12), (True, 5, 10)])
def test_bgm_polls_then_encodes_requested_duration(tmp_path, mock_http, monkeypatch, loop, duration, backend_seconds):
    calls = []

    def respond(request):
        calls.append((request.method, str(request.url)))
        if len(calls) == 1:
            payload = json.loads(request.content)
            assert payload["model"] == "acestep-v15-turbo"
            assert "forest exploration" in payload["prompt"]
            assert ("seamless loop" in payload["prompt"]) == loop
            assert payload["audio_duration"] == backend_seconds
            assert payload["audio_format"] == "wav" and payload["batch_size"] == 1
            assert payload["lyrics"] == "[Instrumental]"
            return ace_response({"task_id": "track-9"})
        if len(calls) in (2, 3):
            assert json.loads(request.content) == {"task_id_list": ["track-9"]}
            if len(calls) == 2:
                return ace_response([{"task_id": "track-9", "status": 0}])
            result = json.dumps([{"file": "/v1/audio?path=theme.wav"}])
            return ace_response([{"task_id": "track-9", "status": 1, "result": result}])
        return httpx.Response(200, content=tone_wav(backend_seconds))

    mock_http(respond)
    monkeypatch.setattr(audio.time, "sleep", lambda _: None)
    result = audio.get_audio_engine().generate_bgm("theme", "forest exploration", duration, loop, str(tmp_path))
    assert calls == [
        ("POST", "http://music.test/ace/release_task"),
        ("POST", "http://music.test/ace/query_result"),
        ("POST", "http://music.test/ace/query_result"),
        ("GET", "http://music.test/ace/v1/audio?path=theme.wav"),
    ]
    assert Path(result) == tmp_path / "theme.ogg"
    assert Path(result).read_bytes().startswith(b"OggS")
    pcm = subprocess.check_output(["ffmpeg", "-v", "error", "-i", result, "-f", "s16le", "pipe:1"])
    samples = len(pcm) // 2
    assert samples / 8000 == pytest.approx(duration, abs=0.05)

    def peak(offset):
        return max(abs(sample) for sample in struct.unpack_from("<80h", pcm, offset * 2))

    middle = peak(8000)
    assert middle > 8000
    edges = [peak(0), peak(min(samples, duration * 8000) - 160)]
    if loop:
        assert max(edges) < middle / 5
    else:
        assert min(edges) > middle / 2


def test_sfx_is_published_as_pcm_wav(tmp_path, mock_http, monkeypatch):
    def respond(request):
        assert request.method == "POST" and str(request.url) == "http://effects.test/custom/generate"
        payload = json.loads(request.content)
        assert payload["model"] == "small-sfx" and "door click" in payload["prompt"]
        assert payload["duration"] == 5
        return httpx.Response(200, content=tone_wav(5))

    mock_http(respond)
    upload = AsyncMock(return_value="stored")
    monkeypatch.setattr(minio_service, "get_minio_service", lambda: SimpleNamespace(upload_asset=upload))
    req = AudioRequest(id="click", type="sfx", description="door click")
    result = asyncio.run(audio.process_audio_task(req, audio.get_audio_engine(), str(tmp_path), "game"))
    path = tmp_path / "click.wav"
    assert result == str(path)
    with wave.open(result, "rb") as track:
        assert (track.getnchannels(), track.getsampwidth(), track.getframerate()) == (1, 2, 8000)
        assert track.getnframes() == 40000
        assert struct.unpack("<3h", track.readframes(3)) == (0, 8192, 16384)
    upload.assert_awaited_once_with(path, "assets/game/audio/click.wav", content_type="audio/wav")


@pytest.mark.parametrize("status", [503, 200], ids=["unavailable", "invalid-wav"])
def test_failed_sfx_preserves_previous_file(tmp_path, mock_http, monkeypatch, status):
    mock_http(lambda _: httpx.Response(status, content=b"not a WAV"))
    upload = AsyncMock()
    monkeypatch.setattr(minio_service, "get_minio_service", lambda: SimpleNamespace(upload_asset=upload))
    path = tmp_path / "click.wav"
    previous = tone_wav(1)
    path.write_bytes(previous)
    req = AudioRequest(id="click", type="sfx", description="door click")
    result = asyncio.run(audio.process_audio_task(req, audio.get_audio_engine(), str(tmp_path), "game"))
    assert result is None
    assert path.read_bytes() == previous and list(tmp_path.iterdir()) == [path]
    upload.assert_not_awaited()


@pytest.mark.parametrize("status,error", [(2, RuntimeError), (0, TimeoutError)])
def test_failed_or_stalled_music_job_stops(tmp_path, mock_http, monkeypatch, status, error):
    def respond(request):
        if request.url.path.endswith("/release_task"):
            return ace_response({"task_id": "track-9"})
        assert request.url.path.endswith("/query_result")
        return ace_response([{"task_id": "track-9", "status": status, "result": "[]"}])

    mock_http(respond)
    monkeypatch.setattr(audio, "time", SimpleNamespace(monotonic=Mock(side_effect=[0, 0, 301]), sleep=Mock()))
    with pytest.raises(error, match="track-9"):
        audio.get_audio_engine().generate_bgm("theme", "forest", 30, False, str(tmp_path))
    assert list(tmp_path.iterdir()) == []
