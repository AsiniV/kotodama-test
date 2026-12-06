"""Shared pytest fixtures for the Kotodama backend test suite.

Everything external (LLM servers, DB, MinIO, Godot) is mocked — the suite
runs fully offline with no GPU / network / hardware requirements.
"""
from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock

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
def ownership_db(tmp_path, monkeypatch):
    """Temporary SQLite with real foreign keys and two users plus an administrator."""
    import anyio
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

    anyio.run(setup)
    monkeypatch.setattr(session, "AsyncSessionLocal", factory)
    yield factory
    anyio.run(engine.dispose)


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
