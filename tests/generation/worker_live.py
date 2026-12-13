"""Start a disposable Compose worker and exercise the real generation and download routes."""
import hashlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from zipfile import ZipFile

import httpx
import pytest
from PIL import Image

from backend.core.config import get_settings
from backend.main import app

pytestmark = pytest.mark.skipif(
    not shutil.which("docker") or not shutil.which("ffmpeg"),
    reason="Requires Docker Compose v2 with a local Linux daemon and FFmpeg for the audio fixture",
)


@pytest.fixture
def web_cli(monkeypatch):
    """Override the ownership fixture's offline CLI. Use the actual Compose worker."""
    from backend.services import export_service

    monkeypatch.setattr(export_service, "_export_service", export_service.GodotExportService())


@pytest.fixture
def compose_worker(monkeypatch, tmp_path):
    with tempfile.TemporaryDirectory(dir=tmp_path) as directory:
        ipc = Path(directory)
        ipc.chmod(0o777)  # Under a private pytest parent, writable by container UID 10001.
        env = dict(os.environ, GODOT_IPC_BIND=str(ipc))
        for key in ("POSTGRES_PASSWORD", "DATABASE_URL", "MINIO_ACCESS_KEY", "MINIO_SECRET_KEY", "SECRET_KEY"):
            env[key] = "unused"
        run = ["docker", "compose", "--env-file", os.devnull, "run", "--build", "--no-deps",
               "-d", "godot-headless"]
        container = subprocess.check_output(run, env=env, text=True).strip().splitlines()[-1]
        try:
            path = ipc / "godot.sock"
            for _ in range(150):
                if path.is_socket():
                    break
                time.sleep(0.1)
            assert path.is_socket(), "Worker did not start"
            settings = get_settings()
            monkeypatch.setattr(settings, "godot_worker_socket", str(path))
            monkeypatch.setattr(settings, "llm_vlm_base_url", "")
            info = json.loads(subprocess.check_output(["docker", "inspect", container]))[0]
            host = info["HostConfig"]
            assert host["NetworkMode"] == "none" and "ALL" in host["CapDrop"]
            assert host["ReadonlyRootfs"] and not host["Privileged"]
            assert host["NanoCpus"] == 2_000_000_000 and host["Memory"] == host["MemorySwap"] == 2**31
            assert {mount["Destination"] for mount in info["Mounts"]} == {"/run/kotodama"}
            print("Compose godot-headless", container[:12], info["Config"]["User"], "network=none, read-only")
            print("Configured limits", host["NanoCpus"], host["Memory"], host["MemorySwap"], host["PidsLimit"])
            print("Docker cgroup driver", subprocess.check_output(
                ["docker", "info", "--format", "{{.CgroupDriver}}"], text=True).strip())
            yield
        finally:
            subprocess.run(["docker", "logs", "--tail", "30", container])
            subprocess.run(["docker", "rm", "-f", container], check=True)


async def test_worker_generation_and_web(start_generation, bearer_for, audio_http, compose_worker, tmp_path):
    state = await start_generation()
    report = state["playtest_report"]
    assert report and state["success"] and report.success, report or state.get("error_message")
    assert report.engine_errors == report.module_errors == 0
    assert report.frames_rendered == 900 and report.player_displacement > 0
    assert "BotPlayer:report " in report.log_output and "Godot Engine v4." in report.log_output
    assert [Path(path).name for path in report.screenshots] == ["frame-1.png", "frame-900.png"]
    evidence = Path(os.environ.get("KOTODAMA_WORKER_ARTIFACTS", tmp_path))
    evidence.mkdir(parents=True, exist_ok=True)
    assert "Godot Engine v4." in Path(report.log_paths[0]).read_text()
    assert "BotPlayer:report " in Path(report.log_paths[-1]).read_text()
    # Do not publish temporary machine paths in the retained report.
    (evidence / "report.json").write_text(
        report.model_dump_json(indent=2, exclude={"log_paths", "screenshots"}) + "\n", encoding="utf-8",
    )
    print("Bot", report.scene, report.frames_rendered, "frames, score", report.stability_score, "zero errors")
    for path in map(Path, report.screenshots):
        assert path.is_relative_to(Path(state["workspace_path"]) / "playtests")
        with Image.open(path) as frame:
            assert frame.format == "PNG" and frame.size == (960, 540)
            assert any(low != high for low, high in frame.convert("RGB").getextrema())
        shutil.copyfile(path, evidence / path.name)
        print(path.name, path.stat().st_size, "bytes", hashlib.sha256(path.read_bytes()).hexdigest())

    pid = Path(state["workspace_path"]).name
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                 headers=bearer_for(1)) as api:
        web = (await api.get(f"/api/v1/generation/status/{pid}")).json()["web_export"]
        job = (await api.get(f"/api/v1/export/status/{web['job_id']}")).json()
        assert web["status"] == "ready" and job["status"] == "completed", job
        assert job["result"]["godot_version"].startswith("4.")
        assert job["result"]["godot_version"] in report.log_output
        print("GET generation/status", web["status"], "GET export/status", job["status"])
        download = await api.get(f"/api/v1/generation/{pid}/download")
        assert download.status_code == 200
        print("GET download", download.status_code, "Godot", job["result"]["godot_version"])
        with ZipFile(io.BytesIO(download.content)) as bundle:
            stem = f"{pid}_web"
            html = bundle.read(stem + ".html")
            assert b"<html" in html.lower() and b"GODOT_THREADS_ENABLED = false" in html
            assert bundle.read(stem + ".js")
            assert bundle.read(stem + ".wasm").startswith(b"\0asm")
            assert bundle.read(stem + ".pck").startswith(b"GDPC")
            for item in bundle.infolist():
                print(item.filename, item.file_size, "bytes", hashlib.sha256(bundle.read(item)).hexdigest())
