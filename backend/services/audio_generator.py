"""Generate Godot audio assets with ACE-Step 1.5, Stable Audio 3 Small-SFX and FFmpeg."""

import asyncio
import hashlib
import json
import logging
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from backend.core import paths
from backend.db.generation import media_prefix
from backend.core.config import get_settings
from backend.schemas.agent_schemas import AudioRequest
from backend.services import generated_policy, media_policy

logger = logging.getLogger("kotodama.services.audio")
_GENERATION_TIMEOUT = 300.0
_SFX_SECONDS = 5
_MANIFEST = ".generated-audio.json"


def _ace_step_data(response: httpx.Response):
    payload = response.raise_for_status().json()
    if payload["code"] != 200:
        raise RuntimeError(f"ACE-Step: {payload.get('error') or payload['code']}")
    return payload["data"]


def _encode_audio(wav: bytes, final_path: Path, options: list[str]) -> str:
    """Publish only a complete encode, including when a request ID is retried."""
    with TemporaryDirectory(dir=final_path.parent) as temp_dir:
        encoded = Path(temp_dir) / f"audio{final_path.suffix}"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-xerror", "-f", "wav", "-i", "pipe:0", *options, str(encoded)],
            input=wav, capture_output=True, check=True, timeout=_GENERATION_TIMEOUT,
        )
        origin = "ace" if final_path.suffix == ".ogg" else "stable"
        media_policy.audio(wav, ".wav", origin, {"output": final_path.name})
        media_policy.audio(encoded.read_bytes(), final_path.suffix, origin, {"output": final_path.name})
        encoded.replace(final_path)
    return str(final_path)


class LocalAudioEngine:
    def generate_bgm(
        self,
        req_id: str,
        desc: str,
        duration: int,
        loop: bool,
        workspace_path: str,
    ) -> str:
        """Submit one instrumental track and encode the requested duration as Vorbis."""
        prompt = f"Video game soundtrack, {desc}, clear production"
        if loop:
            prompt += ", seamless loop, no sudden cuts"
        with httpx.Client(base_url=str(get_settings().ace_step_base_url), timeout=_GENERATION_TIMEOUT) as client:
            task = _ace_step_data(client.post("release_task", json={
                "model": "acestep-v15-turbo",
                "prompt": prompt,
                "lyrics": "[Instrumental]",
                "audio_duration": max(10, duration),  # ACE-Step's minimum is 10 seconds.
                "audio_format": "wav",
                "batch_size": 1,
            }))
            task_id = task["task_id"]
            deadline = time.monotonic() + _GENERATION_TIMEOUT
            while time.monotonic() < deadline:
                job = _ace_step_data(client.post("query_result", json={"task_id_list": [task_id]}))[0]
                if job["status"] == 1:
                    file_url = json.loads(job["result"])[0]["file"]
                    if not file_url.startswith("/v1/audio?"):
                        raise ValueError("ACE-Step returned an invalid audio download path")
                    wav = client.get(file_url).raise_for_status().content
                    break
                if job["status"] != 0:
                    raise RuntimeError(f"ACE-Step task {task_id} failed: {job.get('result')}")
                time.sleep(1)
            else:
                raise TimeoutError(f"Timed out waiting for ACE-Step task {task_id}")

        options = ["-t", str(duration), "-c:a", "libvorbis", "-q:a", "5"]
        if loop:
            options += ["-af", f"afade=t=in:d=0.5,afade=t=out:st={duration - 0.5}:d=0.5"]
        return _encode_audio(wav, Path(workspace_path) / f"{req_id}.ogg", options)

    def generate_sfx(
        self, req_id: str, desc: str, workspace_path: str, *, mono_rate: int | None = None,
    ) -> str:
        """Request one Stable Audio 3 Small-SFX clip and encode it as PCM WAV."""
        with httpx.Client(timeout=_GENERATION_TIMEOUT) as client:
            response = client.post(str(get_settings().stable_audio_sfx_url), json={
                "model": "small-sfx",
                "prompt": f"Sound effect, {desc}, isolated, clean, no background noise",
                "duration": _SFX_SECONDS,
            })
            wav = response.raise_for_status().content
        options = ["-c:a", "pcm_s16le"]
        if mono_rate:
            options.extend(["-ac", "1", "-ar", str(mono_rate)])
        return _encode_audio(wav, Path(workspace_path) / f"{req_id}.wav", options)


_audio_engine: LocalAudioEngine | None = None


def get_audio_engine() -> LocalAudioEngine:
    """Create the shared engine on demand. HTTP starts with the first generation."""
    global _audio_engine
    if _audio_engine is None:
        _audio_engine = LocalAudioEngine()
    return _audio_engine


async def process_audio_task(
    req: AudioRequest,
    engine: LocalAudioEngine,
    workspace_path: str,
    game_id: str,
) -> str | None:
    """Обработка одного AudioRequest из графа или FastAPI BackgroundTasks.

    Возвращает путь к готовому файлу либо None при ошибке.
    """
    try:
        generated_policy.check(req, final=True)
        target = Path(workspace_path) / _filename(req)
        if target.resolve() != target.absolute():
            raise generated_policy.ContentHoldError()
        # A cancelled encoder may finish, but cannot replace a previous project file.
        with TemporaryDirectory(dir=target.parent) as temp:
            if req.type == "bgm":
                result = await asyncio.to_thread(
                    engine.generate_bgm, req.id, req.description, req.duration_sec, req.loop, temp,
                )
            else:
                result = await asyncio.to_thread(engine.generate_sfx, req.id, req.description, temp)
            pending = Path(temp) / target.name
            if result != str(pending) or not pending.is_file() or pending.is_symlink():
                return None
            await asyncio.to_thread(_check_duration, req, pending)
            await asyncio.to_thread(_approve, req, pending)
            pending.replace(target)
        file_path = str(target)

        # Загрузка результата в MinIO (kotodama-assets) — best effort:
        # при недоступном MinIO файл остаётся в workspace.
        try:
            from backend.services.minio_service import get_minio_service

            content_type = "audio/ogg" if req.type == "bgm" else "audio/wav"
            object_name = f"assets/{media_prefix(game_id)}/audio/{Path(file_path).name}"
            uri = await get_minio_service().upload_asset(
                Path(file_path), object_name, content_type=content_type
            )
            logger.info(f"Audio {req.id} uploaded: {uri}")
        except generated_policy.ContentHoldError:
            raise
        except Exception as me:  # noqa: BLE001
            logger.warning(f"MinIO upload skipped for {req.id}: {me}")

        # TODO: обновить статус задачи в БД/Redis, чтобы фронтенд узнал о готовности.

        print(f"✅ Audio {req.id} saved to {file_path}")
        return file_path
    except generated_policy.ContentHoldError:
        raise
    except Exception as e:  # noqa: BLE001
        print(f"❌ Audio generation failed for {req.id}: {e}")
        return None


def valid_audio_id(value: str) -> bool:
    return value not in ("", ".", "..") and Path(value).name == value and "\\" not in value and "\0" not in value


def _filename(req: AudioRequest) -> str:
    if not valid_audio_id(req.id):
        raise ValueError(f"Invalid audio ID: {req.id!r}")
    return req.id + (".ogg" if req.type == "bgm" else ".wav")


def _approve(req: AudioRequest, path: Path) -> media_policy.Approval:
    origin = "ace" if req.type == "bgm" else "stable"
    return media_policy.audio(path.read_bytes(), path.suffix, origin, req.model_dump(mode="json"))


def _stamp(req: AudioRequest, path: Path) -> str | None:
    """Bind the entire normalized request to the exact bytes that passed decoding."""
    if path.is_symlink() or not path.is_file() or not path.stat().st_size:
        return None
    digest = hashlib.sha256(req.model_dump_json().encode() + b"\0")
    digest.update(media_policy.version().encode())
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, lambda: digest).hexdigest()


def _manifest(staging: Path) -> dict[str, str]:
    path = staging / _MANIFEST
    if not path.is_symlink() and path.is_file():
        try:
            data = json.loads(path.read_bytes())
            if isinstance(data, dict):
                return data
        except ValueError:
            pass  # A damaged cache cannot establish readiness.
    return {}


def _check_duration(req: AudioRequest, path: Path) -> None:
    # Force the requested container and decode the complete stream, including its
    # end. FFmpeg can otherwise exit successfully on a short but valid input.
    pcm = subprocess.run(
        ["ffmpeg", "-v", "error", "-xerror", "-f", path.suffix[1:], "-i", str(path),
         "-map", "0:a:0", "-ac", "1", "-ar", "8000", "-f", "s16le", "pipe:1"],
        capture_output=True, check=True, timeout=_GENERATION_TIMEOUT,
    ).stdout
    seconds = req.duration_sec if req.type == "bgm" else _SFX_SECONDS
    if len(pcm) < (seconds - 0.1) * 8000 * 2:  # allow for Vorbis packet rounding
        raise ValueError(f"Incomplete audio for {req.id}")


async def _generate_one(req: AudioRequest, directory: Path, game_id: str) -> str:
    expected = directory / _filename(req)
    async with asyncio.timeout(_GENERATION_TIMEOUT):
        result = await process_audio_task(req, get_audio_engine(), str(directory), game_id)
        if not result or Path(result) != expected:
            raise RuntimeError("no output")
        stamp = await asyncio.to_thread(_stamp, req, expected)
        if not stamp:
            raise RuntimeError("missing or empty output")
        await asyncio.to_thread(_approve, req, expected)
        return stamp


async def prepare_audio(workspace: Path, requests: list[AudioRequest]) -> None:
    """Publish a complete batch in the integrator's canonical staging directory."""
    if not requests:
        return
    staging = workspace / paths.STAGING_ASSETS_DIR_NAME / "audio"
    if staging.resolve() != staging:
        raise ValueError("Unsafe audio staging directory")
    staging.mkdir(parents=True, exist_ok=True)
    previous = _manifest(staging)
    ready: dict[str, str] = {}
    pending: dict[str, AudioRequest] = {}
    for req in requests:
        name = _filename(req)
        if (staging / name).is_symlink():
            raise ValueError(f"Unsafe audio path for {req.id}")
        stamp = previous.get(name)
        if stamp and stamp == await asyncio.to_thread(_stamp, req, staging / name):
            await asyncio.to_thread(_approve, req, staging / name)
            ready[name] = stamp
        else:
            pending[name] = req
    if not pending:
        return

    # A timed-out worker thread must never be able to publish into staging
    # after rollback. Only this coroutine moves files out of the private batch.
    with TemporaryDirectory(dir=staging) as batch:
        directory = Path(batch)
        results = await asyncio.gather(
            *(_generate_one(req, directory, workspace.name) for req in pending.values()),
            return_exceptions=True,
        )
        if any(isinstance(result, generated_policy.ContentHoldError) for result in results):
            raise generated_policy.ContentHoldError()
        for name, result in zip(pending, results, strict=True):
            if isinstance(result, BaseException):
                detail = str(result) or type(result).__name__
                raise RuntimeError(f"{name}: {detail}") from result
            ready[name] = result
        (directory / _MANIFEST).write_text(json.dumps(ready, sort_keys=True), encoding="utf-8")
        for name in pending:
            (directory / name).replace(staging / name)
        (directory / _MANIFEST).replace(staging / _MANIFEST)


def check_project_audio(project: Path, requests: list[AudioRequest]) -> None:
    """Refuse a missing or overwritten copy before playtest and settlement."""
    if not requests:
        return
    manifest = _manifest(project.parent / paths.STAGING_ASSETS_DIR_NAME / "audio")
    for req in requests:
        name = _filename(req)
        folder = "music" if req.type == "bgm" else "audio"
        stamp = manifest.get(name)
        if not stamp or stamp != _stamp(req, project / "assets" / folder / name):
            raise ValueError(f"Missing or changed Godot audio: {name}")
        _approve(req, project / "assets" / folder / name)
