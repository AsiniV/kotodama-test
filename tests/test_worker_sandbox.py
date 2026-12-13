"""Offline checks for the Compose service used by Godot jobs."""
from pathlib import Path

import pytest
import yaml


@pytest.fixture(scope="module")
def worker():
    compose = Path(__file__).resolve().parents[1] / "docker-compose.yml"
    return yaml.safe_load(compose.read_text(encoding="utf-8"))["services"]["godot-headless"]


def test_worker_has_no_network_or_elevated_privileges(worker):
    assert worker["network_mode"] == "none"
    assert "networks" not in worker
    assert not worker.get("ports")
    assert not worker.get("privileged")
    assert not worker.get("cap_add")
    assert "ALL" in worker["cap_drop"]
    assert "no-new-privileges:true" in worker["security_opt"]


def test_worker_mounts_only_private_socket_directory(worker):
    assert worker["volumes"] == ["${GODOT_IPC_BIND:-godot_ipc}:/run/kotodama"]
    assert worker["read_only"] and worker["user"] == "10001:10001"
    assert worker["tmpfs"] == ["/tmp:rw,nosuid,nodev,size=1536m,mode=1777"]
    assert not worker.get("environment") and not worker.get("env_file")
    assert not worker.get("profiles")  # Always available to a normal compose up.


def test_backend_gets_only_read_only_worker_socket():
    path = Path(__file__).resolve().parents[1] / "docker-compose.yml"
    backend = yaml.safe_load(path.read_text())["services"]["backend"]
    assert backend["depends_on"]["godot-headless"]["condition"] == "service_healthy"
    assert backend["environment"]["GODOT_WORKER_SOCKET"] == "/run/kotodama/godot.sock"
    assert "${GODOT_IPC_BIND:-godot_ipc}:/run/kotodama:ro" in backend["volumes"]
    assert not any(key in backend for key in ("privileged", "cap_add", "devices", "pid"))
    assert "docker.sock" not in str(backend) and "DOCKER_HOST" not in str(backend)


def test_worker_has_cpu_and_memory_caps(worker):
    assert 0 < float(worker["cpus"]) <= 2
    assert worker["mem_limit"] == worker["memswap_limit"] == "2g"


def test_every_worker_job_runs_with_a_wall_clock_deadline(worker):
    from backend.services import godot_protocol

    assert worker["restart"] == "no" and worker["pids_limit"] <= 256
    assert godot_protocol.MAX_SECONDS == 300
    assert worker["build"]["dockerfile"] == "docker/Dockerfile.godot"
    root = Path(__file__).resolve().parents[1]
    assert 'ENTRYPOINT ["python", "-Bum", "docker.godot_worker"]' in (root / "docker/Dockerfile.godot").read_text()
    assert "timeout=wire.MAX_SECONDS" in (root / "docker/godot_worker.py").read_text()
