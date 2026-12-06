"""Generate Godot audio assets with ACE-Step 1.5, Stable Audio 3 Small-SFX and FFmpeg."""

import asyncio
import json
import logging
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Optional

import httpx

from backend.core.config import get_settings

logger = logging.getLogger("kotodama.services.audio")
_GENERATION_TIMEOUT = 300.0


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
            ["ffmpeg", "-v", "error", "-f", "wav", "-i", "pipe:0", *options, str(encoded)],
            input=wav, capture_output=True, check=True,
        )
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

    def generate_sfx(self, req_id: str, desc: str, workspace_path: str) -> str:
        """Request one Stable Audio 3 Small-SFX clip and encode it as PCM WAV."""
        with httpx.Client(timeout=_GENERATION_TIMEOUT) as client:
            response = client.post(str(get_settings().stable_audio_sfx_url), json={
                "model": "small-sfx",
                "prompt": f"Sound effect, {desc}, isolated, clean, no background noise",
                "duration": 5,
            })
            wav = response.raise_for_status().content
        return _encode_audio(wav, Path(workspace_path) / f"{req_id}.wav", ["-c:a", "pcm_s16le"])


_audio_engine: Optional[LocalAudioEngine] = None


def get_audio_engine() -> LocalAudioEngine:
    """Create the shared engine on demand. HTTP starts with the first generation."""
    global _audio_engine
    if _audio_engine is None:
        _audio_engine = LocalAudioEngine()
    return _audio_engine


async def process_audio_task(
    req: Any,
    engine: LocalAudioEngine,
    workspace_path: str,
    game_id: str,
) -> Optional[str]:
    """Фоновая обработка одного AudioRequest (вызывается из FastAPI BackgroundTasks).

    req — объект схемы backend.schemas.agent_schemas.AudioRequest.
    Возвращает путь к готовому файлу либо None при ошибке.
    """
    try:
        if req.type == "bgm":
            file_path = await asyncio.to_thread(
                engine.generate_bgm,
                req.id,
                req.description,
                req.duration_sec,
                req.loop,
                workspace_path,
            )
        else:
            file_path = await asyncio.to_thread(
                engine.generate_sfx, req.id, req.description, workspace_path
            )

        # Загрузка результата в MinIO (kotodama-assets) — best effort:
        # при недоступном MinIO файл остаётся в workspace.
        try:
            from backend.services.minio_service import get_minio_service

            content_type = "audio/ogg" if req.type == "bgm" else "audio/wav"
            object_name = f"assets/{game_id}/audio/{Path(file_path).name}"
            uri = await get_minio_service().upload_asset(
                Path(file_path), object_name, content_type=content_type
            )
            logger.info(f"Audio {req.id} uploaded: {uri}")
        except Exception as me:  # noqa: BLE001
            logger.warning(f"MinIO upload skipped for {req.id}: {me}")

        # TODO: обновить статус задачи в БД/Redis, чтобы фронтенд узнал о готовности.

        print(f"✅ Audio {req.id} saved to {file_path}")
        return file_path
    except Exception as e:  # noqa: BLE001
        print(f"❌ Audio generation failed for {req.id}: {e}")
        return None
