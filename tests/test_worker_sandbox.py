"""Offline checks for the Compose service used by one-shot Godot jobs."""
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


def test_worker_mounts_read_only_core_and_writable_workspace(worker):
    # Check every mount so a second writable alias cannot expose the core.
    assert worker["environment"]["GODOT_CORE_PATH"] == "/godot/core"
    assert worker["environment"]["WORKSPACE_ROOT"] == "/app/workspace"
    assert set(worker["volumes"]) == {
        "./godot_core:/godot/core:ro",
        "${WORKSPACE_BIND:-./workspace}:/app/workspace",
        "godot_cache:/root/.local/share/godot",
    }


def test_worker_has_cpu_and_memory_caps(worker):
    assert 0 < float(worker["cpus"]) <= 2
    assert worker["mem_limit"] == worker["memswap_limit"] == "2g"


def test_every_worker_job_runs_with_a_wall_clock_deadline(worker):
    # Compose run replaces command with the job arguments and retains entrypoint.
    assert worker["entrypoint"] == ["timeout", "--signal=KILL", "300s", "godot", "--headless"]
    assert worker["restart"] == "no"
    assert worker["profiles"] == ["worker"]
