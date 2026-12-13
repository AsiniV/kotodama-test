"""Offline checks for tracked credentials, runtime files and frontend build output."""

import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLACEHOLDER = "<CHANGE_ME>"
FRONTEND_INPUTS = [
    "frontend/app/page.tsx",
    "frontend/package.json",
    "frontend/package-lock.json",
    "frontend/next.config.js",
    "frontend/tsconfig.json",
    "frontend/next-env.d.ts",
    "frontend/postcss.config.mjs",
    "frontend/tailwind.config.ts",
    "frontend/.eslintrc.json",
]


def test_local_env_and_runtime_directories_are_ignored():
    rules = {".env", "workspace/", "exports/", ".kotodama_preserved/"}
    assert rules <= set((ROOT / ".gitignore").read_text().splitlines())
    paths = [".env", "workspace/project", "exports/game.zip", ".kotodama_preserved/asset"]
    ignored = subprocess.check_output(
        ["git", "check-ignore", "--", *paths], cwd=ROOT, text=True
    )
    assert set(ignored.splitlines()) == set(paths)
    assert not subprocess.check_output(["git", "ls-files", "--", ".env"], cwd=ROOT)


def test_frontend_inputs_are_tracked_and_build_outputs_are_not():
    outputs = ["frontend/.next", "frontend/node_modules", "frontend/tsconfig.tsbuildinfo"]
    tracked = subprocess.check_output(
        ["git", "ls-files", "--", *outputs, *FRONTEND_INPUTS], cwd=ROOT, text=True
    )
    assert set(tracked.splitlines()) == set(FRONTEND_INPUTS)


def test_frontend_ignore_rules_cover_generated_files_and_spare_inputs():
    generated = [
        "frontend/.next/cache/config.json",
        "frontend/.next/cache/eslint/.cache_wjhkql",
        "frontend/.next/standalone/server.js",
        "frontend/.next/static/chunks/app.js",
        "frontend/node_modules/next/package.json",
        "frontend/tsconfig.tsbuildinfo",
    ]
    # Without --no-index, Git skips tracked inputs even if a rule would hide them.
    ignored = subprocess.check_output(
        ["git", "check-ignore", "--no-index", "--", *generated, *FRONTEND_INPUTS],
        cwd=ROOT, text=True,
    )
    assert set(ignored.splitlines()) == set(generated)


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
