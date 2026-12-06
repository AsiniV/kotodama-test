"""Registration, access tokens and the current authenticated user."""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

import bcrypt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from pydantic import BaseModel, ConfigDict, SecretStr, StringConstraints
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from backend.core.config import Settings, get_settings
from backend.db.session import get_db
from backend.models.schemas import Project, User

router = APIRouter()
bearer = HTTPBearer(auto_error=False)
Database = Annotated[AsyncSession, Depends(get_db)]
Email = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=255, pattern=r"^[^@\s\x00]+@[^@\s\x00]+\.[^@\s\x00]+$")
]


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: Email
    password: SecretStr


class RegisterRequest(LoginRequest):
    username: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00]+$")
    ]


class PublicUser(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    username: str
    is_superuser: bool


class LibraryProject(BaseModel):
    id: str
    name: str
    genre: str | None


class AccountView(PublicUser):
    projects: list[LibraryProject] | None = None


class AccessToken(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "Bearer"})


def _token_settings() -> Settings:
    settings = get_settings()
    if settings.jwt_secret_key.strip() in {"", "<CHANGE_ME>"}:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Configure SECRET_KEY to enable access tokens")
    return settings


def _hash_password(password: bytes) -> bytes:
    return bcrypt.hashpw(password, bcrypt.gensalt())


def _verify_password(password: bytes, stored_hash: str | None) -> bool:
    if stored_hash is None:
        _hash_password(password)  # Do comparable work for an unknown email.
        return False
    try:
        return bcrypt.checkpw(password, stored_hash.encode())
    except ValueError:
        # The seeded administrator has a placeholder until a hash is provisioned.
        return False


@router.post("/register", response_model=PublicUser, status_code=status.HTTP_201_CREATED)
async def register(data: RegisterRequest, db: Database):
    password = data.password.get_secret_value()
    encoded = password.encode()
    if len(password) < 8 or len(encoded) > 72:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "Use at least 8 characters and at most 72 UTF-8 bytes"
        )
    hashed = await run_in_threadpool(_hash_password, encoded)
    user = User(email=data.email, username=data.username, hashed_password=hashed.decode(), is_superuser=False)
    db.add(user)
    try:
        await db.flush()  # Assign the ID and check both unique constraints before returning.
    except IntegrityError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "Email or username already registered") from exc
    return user


@router.post("/login", response_model=AccessToken)
async def login(data: LoginRequest, db: Database):
    password = data.password.get_secret_value().encode()
    if len(password) > 72:
        raise _unauthorized("Invalid email or password")
    user = await db.scalar(select(User).where(User.email == data.email))
    valid = await run_in_threadpool(_verify_password, password, user.hashed_password if user else None)
    if not valid or user is None or not user.is_active:
        raise _unauthorized("Invalid email or password")

    settings = _token_settings()
    expires = datetime.now(UTC) + timedelta(minutes=settings.access_token_expire_minutes)
    token = jwt.encode({"sub": str(user.id), "exp": expires}, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return AccessToken(access_token=token)


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)], db: Database
) -> User:
    if credentials is None:
        raise _unauthorized("Bearer token required")
    return await authenticate_token(credentials.credentials, db)


async def require_admin(user: Annotated[User, Depends(get_current_user)]) -> User:
    if not user.is_superuser:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Administrator access required")
    return user


async def authenticate_token(token: str, db: Database, *, audience: str | None = None) -> User:
    settings = _token_settings()
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            audience=audience,
            options={"require_exp": True, "require_sub": True, "require_aud": audience is not None},
        )
        user_id = int(claims["sub"])
        if not 1 <= user_id <= 2**31 - 1:  # users.id is a PostgreSQL INTEGER.
            raise ValueError("Invalid user ID")
    except (JWTError, ValueError, TypeError, OverflowError) as exc:
        raise _unauthorized("Invalid access token") from exc

    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise _unauthorized("Invalid access token")
    return user


@router.get("/me", response_model=AccountView, response_model_exclude_unset=True)
async def me(
    user: Annotated[User, Depends(get_current_user)], db: Database, include_projects: bool = False,
):
    account = AccountView(**PublicUser.model_validate(user).model_dump())
    if include_projects:
        projects = await db.execute(
            select(Project.id, Project.name, Project.genre).where(Project.user_id == user.id)
            .order_by(Project.created_at.desc(), Project.id)
        )
        account.projects = [LibraryProject(**row) for row in projects.mappings()]
    return account
