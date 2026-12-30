"""Shared pytest fixtures for the Kotodama backend test suite.

Everything external (LLM servers, DB, MinIO, Godot) is mocked — the suite
runs fully offline with no GPU / network / hardware requirements.
"""
from __future__ import annotations

import json
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, Mock

import httpx
import pytest


@pytest.fixture(autouse=True)
def _offline_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Force deterministic offline settings for every test."""
    monkeypatch.setenv("LLM_BACKEND", "ollama")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)


@pytest.fixture
def memory_progress(monkeypatch: pytest.MonkeyPatch):
    """Keep graph progress in a fresh local store, including terminal events."""
    from backend.services import progress_service

    service = progress_service.ProgressService(
        db_persist_hook=AsyncMock(return_value=None),
        db_load_hook=AsyncMock(return_value=None),
    )
    monkeypatch.setattr(progress_service, "_progress_service", service)
    return service


@pytest.fixture
def player_animation_ir(tmp_path, monkeypatch):
    """Use the actual Phase 34a strips. A stationary enemy also blocks the hero's path."""
    import shutil

    from backend.core import paths
    from backend.schemas.agent_schemas import GeneratedAsset
    from backend.services.ir_assembler import assemble_game_ir

    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")
    source = paths.REPO_ROOT / "tests/generation/artifacts/phase-34a"
    shutil.copytree(source / "assets", paths.staging_assets_path("animation"))
    manifest = json.loads((source / "data/player_animations.json").read_bytes())
    asset = GeneratedAsset(
        slot="player", path=manifest["path"], clips=manifest["clips"], dimensions=(48, 48),
        asset_type="sprite", tags=[], used_in=[], prompt_used="courier", provider="local",
        generated_at="2026-12-12T00:00:00Z",
    )
    result = assemble_game_ir({
        "generated_assets": [asset], "audio_requests": [],
        "camera": {"follow_smoothing": 0, "deadzone_px": 0, "zoom": 2},
        "entities": [
            {"id": "sprout", "type": "player", "position_x": 100, "position_y": 100,
             "components": {"movement": {"behavior": "player", "speed": 120},
                            "combat": {"attack_range": 64}, "sprite": {"z_index": 3}}},
            {"id": "guard", "type": "enemy", "position_x": 260, "position_y": 100,
             "components": {"combat": {"attack_range": 56}}},
        ],
    })
    assert result.ok, result.error_summary
    return result.ir


@pytest.fixture
def runtime_audio_ir():
    """Two adjoining rooms. The player starts within reach of the bell."""
    from backend.services.ir_assembler import assemble_game_ir

    result = assemble_game_ir({
        "level_layout": {
            "algorithm": "bsp", "width": 100, "height": 64,
            "rooms": [
                {"x": 70, "y": 48, "width": 8, "height": 6, "room_type": "start"},
                {"x": 78, "y": 48, "width": 10, "height": 6, "room_type": "end"},
            ],
            "start_room": "room_0", "end_room": "room_1", "corridors": [],
            "enemy_spawn_points": [], "item_spawn_points": [], "points_of_interest": [],
        },
        "entities": [
            {"id": "hero", "type": "player", "components": {"movement": {"behavior": "player", "speed": 160}}},
            {"id": "bell", "type": "decoration", "position_x": 74, "position_y": 51,
             "components": {"interactable": {"trigger": "interact"}}},
        ],
        "audio_requests": [
            {"id": "grove", "type": "bgm", "description": "Grove theme", "loop": True},
            {"id": "chime", "type": "sfx", "description": "Bell strike"},
            {"id": "tower", "type": "bgm", "description": "Tower theme", "loop": True},
        ],
    })
    assert result.ok, result.error_summary
    return result.ir


@pytest.fixture
def audio_storage(monkeypatch):
    from backend.services import minio_service

    upload = AsyncMock(return_value="stored")
    monkeypatch.setattr(minio_service, "get_minio_service", lambda: SimpleNamespace(upload_asset=upload))
    return upload


@pytest.fixture
def audio_http(monkeypatch, audio_storage):
    """Keep both production clients. Only their HTTP transport is scripted."""
    import io
    import wave

    from backend.services import audio_generator as audio

    def respond(request):
        if request.url.path.endswith("/release_task"):
            return httpx.Response(200, json={"code": 200, "data": {"task_id": "track"}})
        if request.url.path.endswith("/query_result"):
            result = json.dumps([{"file": "/v1/audio?path=theme.wav"}])
            return httpx.Response(200, json={"code": 200, "data": [{"status": 1, "result": result}]})
        # Also usable by the Godot and FFmpeg checks with real encoding.
        seconds = 60 if request.method == "GET" else 5
        out = io.BytesIO()
        with wave.open(out, "wb") as track:
            track.setparams((1, 1, 8000, 0, "NONE", "not compressed"))
            track.writeframes(bytes([128, 160, 192, 160, 128, 96, 64, 96]) * (1000 * seconds))
        return httpx.Response(200, content=out.getvalue())

    handler = Mock(side_effect=respond)
    client = partial(httpx.Client, transport=httpx.MockTransport(handler))
    monkeypatch.setattr(audio, "httpx", SimpleNamespace(Client=client))
    return handler


@pytest.fixture
def offline_audio(monkeypatch, audio_http):
    """Mock FFmpeg only in offline graph runs, including the duration probe."""
    from backend.services import audio_generator as audio

    def ffmpeg(args, **kwargs):
        assert args[0] == "ffmpeg" and kwargs["check"]
        if args[-1] == "pipe:1":
            path = Path(args[args.index("-i") + 1])
            assert path.read_bytes().startswith((b"OggS", b"RIFF"))
            seconds = 60 if path.suffix == ".ogg" else 5
            return SimpleNamespace(stdout=bytes(seconds * 16000))
        output = Path(args[-1])
        header = b"OggS" if output.suffix == ".ogg" else b"RIFF"
        output.write_bytes(header + kwargs["input"][:64] + str(args[1:-1]).encode())

    # The mock encoder above emits a header and arguments, no real audio packets.
    # Simulate the independent media decoder for these exact synthetic outputs.
    decode = audio.media_policy._decode_audio

    def decode_fixture(data, suffix):
        if data.startswith((b"OggSRIFF", b"RIFFRIFF")) and b"pipe:0" in data:
            return bytes(16000), 8000
        return decode(data, suffix)

    monkeypatch.setattr(audio.media_policy, "_decode_audio", decode_fixture)
    run = Mock(side_effect=ffmpeg)
    monkeypatch.setattr(audio, "subprocess", SimpleNamespace(run=run))
    return run


class ScriptedLLMClient:
    """Fake LLMClient whose ``generate`` returns pre-scripted payloads.

    Each payload may be a JSON string or an already-built object. The raw
    text is validated against the requested response model exactly like the
    real client does, so schema-repair behaviour can be exercised by
    patching the underlying transport instead.
    """

    def __init__(self, payloads: list[Any]):
        self.payloads = list(payloads)
        self.calls: list[dict[str, Any]] = []

    async def generate(self, **kwargs: Any):
        from pydantic import BaseModel

        self.calls.append(kwargs)
        payload = self.payloads[min(len(self.calls) - 1, len(self.payloads) - 1)]
        if isinstance(payload, BaseModel):
            return payload
        model = kwargs["response_model"]
        return model.model_validate(json.loads(payload) if isinstance(payload, str) else payload)


@pytest.fixture
def install_fake_llm(monkeypatch: pytest.MonkeyPatch):
    """Install a ScriptedLLMClient as the process-wide LLM client factory."""
    import backend.services.llm_client as llm_client

    def _install(payloads: list[Any]) -> ScriptedLLMClient:
        fake = ScriptedLLMClient(payloads)

        async def _get_llm_client(settings=None):
            return fake

        monkeypatch.setattr(llm_client, "get_llm_client", _get_llm_client)
        # Agents import get_llm_client lazily inside BaseAgent._call_llm via the
        # module attribute, so patching the module is sufficient.
        return fake

    return _install


@pytest.fixture
async def worker_socket(monkeypatch, tmp_path):
    """Use the production protocol and worker on a private Unix socket, with a scripted CLI."""
    import asyncio
    import tempfile

    from backend.core.config import get_settings
    from docker import godot_worker

    tasks = []
    cli = AsyncMock()
    monkeypatch.setattr(godot_worker, "run_process", cli)

    async def accept(reader, writer):
        tasks.append(asyncio.current_task())
        try:
            with tempfile.TemporaryDirectory(dir=tmp_path) as root:
                await godot_worker.handle(reader, writer, Path(root), "4.3.stable")
        finally:
            writer.close()

    with tempfile.TemporaryDirectory() as ipc:
        path = str(Path(ipc) / "worker.sock")
        monkeypatch.setenv("GODOT_WORKER_SOCKET", path)
        get_settings.cache_clear()
        async with await asyncio.start_unix_server(accept, path=path):
            yield cli
        get_settings.cache_clear()
        await asyncio.gather(*tasks)


@pytest.fixture
def offline_renderer(monkeypatch):
    """Script the two X11 observations only. Keep the static review and signed manifests."""
    from backend.services import release_policy as policy

    async def capture(project):
        v3 = (project / policy.godot_v3.MAIN_SCENE).exists()
        scene = policy.godot_v3.MAIN_SCENE if v3 else policy.MAIN_SCENE_PATH
        state = {
            "scene": "res://" + scene, "camera": "Camera3D" if v3 else "Camera2D",
            "view": "fixture", "framing": [75, 0.05, 4000] if v3 else [1, 1], "poses": [], "audio": [],
        }
        frame = policy.paths.REPO_ROOT / "tests/live/artifacts/h10/loop/frame-1.png"
        return "4.3.stable", [dict(state, tick=t) for t in (1, 48)], [frame.read_bytes()] * 2

    monkeypatch.setattr(policy, "_capture", capture)
    return capture


def fixture_review(project, thumbnail=None):
    """Seed private approval for intentionally incomplete CLI/ownership test doubles."""
    from backend.services import release_policy as policy

    files = policy.module_edit.file_hashes(project)
    digest = policy.snapshot(project)
    policy._write(digest, dict(snapshot=digest, files=files, decision="allow", frames=[{}, {}],
                               components=files, thumbnail=thumbnail, policy=policy.version(), engine="4.3.stable"))
    return digest


def fixture_export(entry, project, platform="web"):
    from backend.services import release_policy as policy

    policy.bind_export(entry, entry, project, project, platform, engine="4.3.stable" if platform == "web" else "fastlane",
                       expected=fixture_review(project))


@pytest.fixture
def web_cli(monkeypatch, worker_socket, offline_renderer):
    """HTTP tests use real dispatch, with only the worker CLI scripted."""
    from backend.services import export_service

    async def run(project, mode, *args):
        if mode == "--import":
            return
        html = Path(args[-1])
        for ext, data in {".html": b"<html></html>", ".js": b"engine", ".wasm": b"\0asm", ".pck": b"GDPC"}.items():
            html.with_suffix(ext).write_bytes(data)

    cli = AsyncMock(side_effect=run)

    async def simulate(command, project, env, log):
        assert command[1:4] == ["--headless", "--path", str(project)]
        log.touch()
        try:
            await cli(project, *command[4:])
        except RuntimeError as exc:
            log.write_text(str(exc))
            return 1
        return 0

    worker_socket.side_effect = simulate
    monkeypatch.setattr(export_service, "_export_service", export_service.GodotExportService())
    return cli


@pytest.fixture
async def ownership_db(tmp_path, monkeypatch, web_cli):
    """Temporary SQLite with real foreign keys and two users plus an administrator."""
    from sqlalchemy import event
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    from backend.db import session
    from backend.models.schemas import User

    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'ownership.db'}", poolclass=NullPool)

    @event.listens_for(engine.sync_engine, "connect")
    def foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def setup():
        from backend.core.config import get_settings
        from backend.db.billing import initialize_schema

        async with engine.begin() as conn:
            await conn.run_sync(initialize_schema, get_settings().billing_plans_path)
        async with factory.begin() as db:
            for i, name in enumerate(("alice", "bob", "admin"), 1):
                db.add(User(id=i, email=f"{name}@example.org", username=name,
                            hashed_password="unused", is_superuser=name == "admin"))

    await setup()
    monkeypatch.setattr(session, "AsyncSessionLocal", factory)
    yield factory
    await engine.dispose()


@pytest.fixture
def bearer_for(monkeypatch):
    import secrets
    from datetime import UTC, datetime, timedelta
    from jose import jwt
    from backend.core.config import get_settings

    key = secrets.token_hex(32)
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.setenv("SECRET_KEY", key)
    monkeypatch.setenv("JWT_ALGORITHM", "HS256")
    get_settings.cache_clear()

    def headers(user_id):
        token = jwt.encode({"sub": str(user_id), "exp": datetime.now(UTC) + timedelta(minutes=5)}, key)
        return {"Authorization": f"Bearer {token}"}

    yield headers
    get_settings.cache_clear()
