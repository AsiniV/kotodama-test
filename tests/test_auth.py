"""Exercise the mounted auth routes with real bcrypt, JWT and a temporary SQLite database."""

import secrets
from datetime import UTC, datetime, timedelta

import bcrypt
import httpx
import pytest
from jose import jwt
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.core.config import get_settings
from backend.db import session
from backend.main import app
from backend.models.schemas import User

AUTH = "/api/v1/auth"
LOGIN = {"email": "alice@example.org", "password": "correct horse battery"}
REGISTER = {**LOGIN, "username": "alice"}


@pytest.fixture
async def sessions(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'users.db'}")
    factory = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(session, "AsyncSessionLocal", factory)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(User.__table__.create)
        yield factory
    finally:
        await engine.dispose()


@pytest.fixture
async def client(sessions, monkeypatch):
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.setenv("SECRET_KEY", secrets.token_hex(32))
    monkeypatch.setenv("JWT_ALGORITHM", "HS256")
    monkeypatch.setenv("ACCESS_TOKEN_EXPIRE_MINUTES", "5")
    get_settings.cache_clear()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
            yield http
    finally:
        get_settings.cache_clear()


@pytest.fixture
async def account(client):
    response = await client.post(f"{AUTH}/register", json=REGISTER)
    assert response.status_code == 201
    return response.json()


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


async def test_register_login_me(client, sessions, account):
    assert account == {"id": account["id"], "email": LOGIN["email"], "username": "alice", "is_superuser": False}
    async with sessions() as db:
        user = await db.get(User, account["id"])
        assert bcrypt.checkpw(LOGIN["password"].encode(), user.hashed_password.encode())

    before_login = int(datetime.now(UTC).timestamp())
    response = await client.post(f"{AUTH}/login", json=LOGIN)
    assert response.status_code == 200
    token = response.json()["access_token"]
    assert response.json()["token_type"] == "bearer"
    claims = jwt.decode(token, get_settings().jwt_secret_key, algorithms=["HS256"])
    assert claims["sub"] == str(account["id"])
    assert before_login + 300 <= claims["exp"] <= int(datetime.now(UTC).timestamp()) + 300

    me = await client.get(f"{AUTH}/me", headers=bearer(token))
    assert me.status_code == 200
    assert me.json() == account


async def test_duplicate_email_or_username(client, account):
    for change in ({"username": "bob"}, {"email": "bob@example.org"}):
        response = await client.post(f"{AUTH}/register", json={**REGISTER, **change})
        assert response.status_code == 409
    assert (await client.post(f"{AUTH}/login", json=LOGIN)).status_code == 200


async def test_registration_rejects_superuser_and_overlong_password(client):
    for change in ({"is_superuser": True}, {"password": "я" * 37}):
        response = await client.post(f"{AUTH}/register", json={**REGISTER, **change})
        assert response.status_code == 422


async def test_invalid_login(client, account):
    wrong = await client.post(f"{AUTH}/login", json={**LOGIN, "password": "wrong password"})
    unknown = await client.post(f"{AUTH}/login", json={**LOGIN, "email": "missing@example.org"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert wrong.headers["www-authenticate"] == "Bearer"


async def test_me_requires_bearer(client):
    response = await client.get(f"{AUTH}/me")
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


async def test_me_rejects_invalid_tokens(client, account):
    key = get_settings().jwt_secret_key
    subject = str(account["id"])
    now = datetime.now(UTC)
    claims = {"sub": subject, "exp": now + timedelta(minutes=5)}
    for token in (
        "malformed",
        jwt.encode(claims, secrets.token_hex(32)),
        jwt.encode(claims, key, algorithm="HS384"),
        jwt.encode({**claims, "exp": now - timedelta(minutes=1)}, key),
        jwt.encode({"sub": subject}, key),
        jwt.encode({"exp": claims["exp"]}, key),
        jwt.encode({**claims, "sub": "missing"}, key),
        jwt.encode({**claims, "sub": "999"}, key),
    ):
        assert (await client.get(f"{AUTH}/me", headers=bearer(token))).status_code == 401


async def test_me_reads_current_admin_and_active_flags(client, sessions, account):
    token = (await client.post(f"{AUTH}/login", json=LOGIN)).json()["access_token"]
    async with sessions.begin() as db:
        user = await db.get(User, account["id"])
        user.is_superuser = True
    assert (await client.get(f"{AUTH}/me", headers=bearer(token))).json()["is_superuser"] is True

    async with sessions.begin() as db:
        user = await db.get(User, account["id"])
        user.is_active = False
    assert (await client.get(f"{AUTH}/me", headers=bearer(token))).status_code == 401
    assert (await client.post(f"{AUTH}/login", json=LOGIN)).status_code == 401


async def test_placeholder_key_cannot_issue_or_accept_tokens(client, monkeypatch, account):
    monkeypatch.setenv("SECRET_KEY", "<CHANGE_ME>")
    get_settings.cache_clear()
    assert (await client.post(f"{AUTH}/login", json=LOGIN)).status_code == 503
    token = jwt.encode({"sub": str(account["id"]), "exp": datetime.now(UTC) + timedelta(minutes=5)}, "<CHANGE_ME>")
    assert (await client.get(f"{AUTH}/me", headers=bearer(token))).status_code == 503
