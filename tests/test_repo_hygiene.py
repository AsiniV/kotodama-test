"""Offline checks for tracked credentials and local runtime files."""

import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLACEHOLDER = "<CHANGE_ME>"


def test_local_env_and_runtime_directories_are_ignored():
    rules = {".env", "workspace/", "exports/", ".kotodama_preserved/"}
    assert rules <= set((ROOT / ".gitignore").read_text().splitlines())
    paths = [".env", "workspace/project", "exports/game.zip", ".kotodama_preserved/asset"]
    ignored = subprocess.check_output(
        ["git", "check-ignore", "--", *paths], cwd=ROOT, text=True
    )
    assert set(ignored.splitlines()) == set(paths)
    assert not subprocess.check_output(["git", "ls-files", "--", ".env"], cwd=ROOT)


def test_example_credentials_are_placeholders():
    # Include optional (commented) assignments and check every definition.
    example = (ROOT / ".env.example").read_text()
    assignments = re.findall(
        r"^[ \t]*#?[ \t]*(?:export[ \t]+)?([A-Z][A-Z0-9_]*)[ \t]*=[ \t]*(.*)$",
        example,
        re.MULTILINE,
    )
    required = {
        "POSTGRES_PASSWORD", "DATABASE_URL", "MINIO_ACCESS_KEY", "MINIO_SECRET_KEY", "SECRET_KEY"
    }
    assert required <= {name for name, _ in assignments}
    secret_name = re.compile(
        r"(?:^|_)(?:PASSWORD|SECRET|SECRET_KEY|ACCESS_KEY|API_KEY|TOKEN)$"
    )
    allowed_passwords = (None, PLACEHOLDER, "${POSTGRES_PASSWORD}")
    for name, raw in assignments:
        value = raw.partition(" #")[0].strip().strip("\"'")
        if secret_name.search(name) and value != PLACEHOLDER:
            pytest.fail(f"{name} must use {PLACEHOLDER}")
        if "://" in value and urlsplit(value).password not in allowed_passwords:
            pytest.fail(f"{name} contains a literal URL password")
