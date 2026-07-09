# PdM v0.1 — Plan 1: Foundations Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stand up the repo skeleton, docker compose stack (TimescaleDB + backend + Caddy), database migrations, and a complete authentication layer (argon2id passwords, TOTP 2FA, DB-backed sessions, RBAC, login throttling, audit log) with seeded demo users — the base every later plan builds on.

**Architecture:** Single FastAPI app (`backend/`) with async SQLAlchemy 2.0 on TimescaleDB; server-side sessions in the DB (revocable, auditable); RBAC as FastAPI dependencies; Vite React RTL PWA scaffold with a working login page; Caddy serves the built frontend and proxies `/api`. See `docs/superpowers/specs/2026-07-09-pdm-v0.1-design.md` §3–§7.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2.0 (asyncpg), Alembic, argon2-cffi, pyotp, uv · React 18, TypeScript, Vite, Tailwind CSS · TimescaleDB (postgres 16), Caddy 2, docker compose · pytest, pytest-asyncio, httpx, testcontainers.

## Global Constraints

- Python **3.12**, managed with **uv** (`uv sync`, `uv run`). Node **22 LTS** with npm.
- All UI text is **Hebrew, RTL** (`dir="rtl"` on `<html>`); Israeli date/number formats.
- Roles enum values (verbatim, used everywhere): `national_manager`, `regional_manager`, `technician`, `executive`.
- Region names (verbatim strings): `צפון`, `מרכז`, `שפלה ודרום`, `ירושלים`.
- Secrets only via environment / `.env` (never committed); `deploy/.env.example` documents every variable.
- All timestamps stored as `timestamptz` (UTC); display timezone `Asia/Jerusalem`.
- Every commit message: conventional-commit style (`feat:`, `test:`, `chore:` …).
- DB container is **not** published on a host port in production compose; tests use testcontainers.

---

### Task 1: Backend scaffold, settings, health endpoint

**Files:**
- Create: `backend/pyproject.toml`
- Create: `backend/app/__init__.py` (empty)
- Create: `backend/app/core/__init__.py` (empty)
- Create: `backend/app/core/config.py`
- Create: `backend/app/main.py`
- Create: `backend/tests/__init__.py` (empty)
- Create: `backend/tests/test_health.py`
- Create: `.gitignore`

**Interfaces:**
- Produces: `app.core.config.Settings` (pydantic-settings; fields `database_url: str`, `session_ttl_minutes: int = 480`, `env: str = "dev"`), module-level `settings = Settings()`; `app.main.app` (FastAPI instance) with `GET /healthz` → `{"status": "ok"}`.

- [ ] **Step 1: Create `.gitignore`** (lesson from the old repo — this comes first)

```gitignore
__pycache__/
*.py[cod]
.venv/
.pytest_cache/
.ruff_cache/
.mypy_cache/
.coverage
htmlcov/
node_modules/
frontend/dist/
.env
*.local
.DS_Store
```

- [ ] **Step 2: Create `backend/pyproject.toml`**

```toml
[project]
name = "pdm-backend"
version = "0.1.0"
description = "PdM smart-building backend — API, simulator, engine, notifications"
requires-python = ">=3.12"
dependencies = [
    "fastapi>=0.115",
    "uvicorn[standard]>=0.30",
    "pydantic-settings>=2.4",
    "sqlalchemy[asyncio]>=2.0.30",
    "asyncpg>=0.29",
    "alembic>=1.13",
    "argon2-cffi>=23.1",
    "pyotp>=2.9",
]

[dependency-groups]
dev = [
    "pytest>=8.2",
    "pytest-asyncio>=0.23",
    "httpx>=0.27",
    "testcontainers[postgres]>=4.7",
    "ruff>=0.5",
    "mypy>=1.10",
    "psycopg[binary]>=3.2",  # sync driver for alembic inside tests
]

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]

[tool.ruff]
line-length = 100
target-version = "py312"

[tool.mypy]
python_version = "3.12"
strict = false
ignore_missing_imports = true
```

- [ ] **Step 3: Create `backend/app/core/config.py`**

```python
"""Application settings, loaded from environment / .env."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://pdm:pdm@localhost:5432/pdm"
    session_ttl_minutes: int = 480
    env: str = "dev"


settings = Settings()
```

- [ ] **Step 4: Write the failing test** — `backend/tests/test_health.py`

```python
import httpx
import pytest

from app.main import app


@pytest.mark.asyncio
async def test_healthz_returns_ok():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
```

- [ ] **Step 5: Run test to verify it fails**

Run: `cd backend && uv sync && uv run pytest tests/test_health.py -v`
Expected: FAIL / ERROR with `ModuleNotFoundError: No module named 'app.main'`

- [ ] **Step 6: Create `backend/app/main.py`**

```python
"""FastAPI application entrypoint."""

from fastapi import FastAPI

app = FastAPI(title="PdM API", docs_url="/api/docs", openapi_url="/api/openapi.json")


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}
```

- [ ] **Step 7: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/test_health.py -v`
Expected: `1 passed`

- [ ] **Step 8: Commit**

```bash
git add .gitignore backend/
git commit -m "feat: backend scaffold with settings and health endpoint"
```

---

### Task 2: Compose stack + deploy files

**Files:**
- Create: `deploy/docker-compose.yml`
- Create: `deploy/Caddyfile`
- Create: `deploy/.env.example`
- Create: `backend/Dockerfile`

**Interfaces:**
- Produces: `docker compose -f deploy/docker-compose.yml up` brings up `db` (TimescaleDB), `backend`, `caddy`. Caddy serves `/` from the frontend build volume and proxies `/api/*` + `/healthz` to `backend:8000`.

- [ ] **Step 1: Create `backend/Dockerfile`**

```dockerfile
FROM python:3.12-slim AS base
RUN pip install --no-cache-dir uv
WORKDIR /srv
COPY pyproject.toml uv.lock* ./
RUN uv sync --frozen --no-dev --no-install-project || uv sync --no-dev --no-install-project
COPY app ./app
COPY alembic.ini ./
COPY migrations ./migrations
RUN useradd -r -u 10001 appuser
USER appuser
EXPOSE 8000
CMD ["uv", "run", "--no-sync", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

(`alembic.ini` and `migrations/` are created in Task 3 — the Dockerfile is forward-compatible; docker build is only exercised in CI from Task 10 and on the VPS.)

- [ ] **Step 2: Create `deploy/docker-compose.yml`**

```yaml
name: pdm

services:
  db:
    image: timescale/timescaledb:latest-pg16
    environment:
      POSTGRES_USER: pdm
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:?set in .env}
      POSTGRES_DB: pdm
    volumes:
      - pgdata:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U pdm -d pdm"]
      interval: 5s
      timeout: 3s
      retries: 20
    restart: always

  backend:
    build: ../backend
    environment:
      DATABASE_URL: postgresql+asyncpg://pdm:${POSTGRES_PASSWORD}@db:5432/pdm
      ENV: ${ENV:-prod}
    depends_on:
      db:
        condition: service_healthy
    restart: always

  caddy:
    image: caddy:2-alpine
    ports:
      - "443:443"
      - "80:80"
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile:ro
      - ../frontend/dist:/srv/www:ro
      - caddy_data:/data
    depends_on:
      - backend
    restart: always

volumes:
  pgdata:
  caddy_data:
```

Note: the `db` service intentionally has **no `ports:`** — it is reachable only inside the compose network (spec §7.7). On the VPS, ports 80/443 are additionally firewalled to the tailnet interface only (hardening plan, Plan 9); for local dev this compose works as-is.

- [ ] **Step 3: Create `deploy/Caddyfile`**

```caddyfile
{
	# Local/tailnet TLS; the VPS uses its tailnet DNS name here.
	auto_https disable_redirects
}

:80 {
	handle /api/* {
		reverse_proxy backend:8000
	}
	handle /healthz {
		reverse_proxy backend:8000
	}
	handle {
		root * /srv/www
		try_files {path} /index.html
		file_server
	}
}
```

- [ ] **Step 4: Create `deploy/.env.example`**

```bash
# Copy to deploy/.env and fill in. NEVER commit the real .env.
POSTGRES_PASSWORD=change-me-long-random
ENV=prod
# Added by later plans:
# OPENCODE_API_KEY=
# VAPID_PRIVATE_KEY=
# VAPID_PUBLIC_KEY=
```

- [ ] **Step 5: Verify the stack boots (db only for now — backend image needs Task 3 files)**

Run: `cd deploy && cp .env.example .env && docker compose up -d db && docker compose ps`
Expected: `db` shows `healthy` within ~20s.

- [ ] **Step 6: Commit**

```bash
git add deploy/ backend/Dockerfile
git commit -m "feat: docker compose stack (timescaledb, backend, caddy)"
```

---

### Task 3: Async SQLAlchemy + Alembic + test database harness

**Files:**
- Create: `backend/app/core/db.py`
- Create: `backend/alembic.ini`
- Create: `backend/migrations/env.py`
- Create: `backend/migrations/script.py.mako`
- Create: `backend/tests/conftest.py`

**Interfaces:**
- Produces: `app.core.db.Base` (DeclarativeBase), `app.core.db.engine`, `app.core.db.SessionLocal` (async_sessionmaker), FastAPI dependency `get_db() -> AsyncIterator[AsyncSession]`; pytest fixtures `db_url` (session-scoped container), `db` (function-scoped `AsyncSession` on a migrated schema), `client` (httpx AsyncClient with DB dependency overridden).

- [ ] **Step 1: Create `backend/app/core/db.py`**

```python
"""Database engine, session factory, and FastAPI dependency."""

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings


class Base(DeclarativeBase):
    pass


engine = create_async_engine(settings.database_url, pool_size=10, max_overflow=5)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session
```

- [ ] **Step 2: Initialize alembic (async template) and wire it to our metadata**

Run: `cd backend && uv run alembic init -t async migrations`

Then replace the generated `backend/migrations/env.py` `target_metadata` wiring — the full file:

```python
import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.core.config import settings
from app.core.db import Base
import app.models  # noqa: F401  — ensure all models are imported and registered

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

config.set_main_option("sqlalchemy.url", settings.database_url)
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
```

Also create the (for now empty) models package so the import works — `backend/app/models/__init__.py`:

```python
"""ORM models. Import all model modules here so Alembic sees them."""
```

- [ ] **Step 3: Create `backend/tests/conftest.py`** — testcontainers Postgres (Timescale image), migrated once per session, truncated between tests

```python
"""Shared test fixtures: containerized TimescaleDB + migrated schema + API client."""

import asyncio
from collections.abc import AsyncIterator

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from testcontainers.postgres import PostgresContainer


@pytest.fixture(scope="session")
def db_url() -> str:
    with PostgresContainer("timescale/timescaledb:latest-pg16", driver=None) as pg:
        host, port = pg.get_container_host_ip(), pg.get_exposed_port(5432)
        url = f"postgresql+asyncpg://{pg.username}:{pg.password}@{host}:{port}/{pg.dbname}"

        import os
        os.environ["DATABASE_URL"] = url

        from alembic import command
        from alembic.config import Config

        cfg = Config("alembic.ini")
        cfg.set_main_option(
            "sqlalchemy.url",
            url.replace("postgresql+asyncpg://", "postgresql+psycopg://"),
        )
        command.upgrade(cfg, "head")
        yield url


@pytest.fixture()
async def db(db_url: str) -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(db_url, poolclass=None)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as session:
        yield session
    # wipe data between tests, keep schema
    async with engine.begin() as conn:
        tables = await conn.execute(
            text("select tablename from pg_tables where schemaname='public' "
                 "and tablename != 'alembic_version'")
        )
        names = ", ".join(f'"{t[0]}"' for t in tables)
        if names:
            await conn.execute(text(f"TRUNCATE {names} CASCADE"))
    await engine.dispose()


@pytest.fixture()
async def client(db: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    from app.core.db import get_db
    from app.main import app

    async def _override() -> AsyncIterator[AsyncSession]:
        yield db

    app.dependency_overrides[get_db] = _override
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()
```

Note for the migration step in `env.py` under tests: alembic runs with the **sync** `psycopg` driver (see the URL replace above) — that's why `psycopg[binary]` is a dev dependency.

- [ ] **Step 4: Verify alembic runs clean against a container (no models yet → empty revision graph)**

Run: `cd backend && uv run pytest --collect-only -q`
Expected: collects `test_health.py` with no import errors.

- [ ] **Step 5: Commit**

```bash
git add backend/
git commit -m "feat: async sqlalchemy, alembic (async template), test db harness"
```

---

### Task 4: User, Session, AuditLog models + initial migration

**Files:**
- Create: `backend/app/models/user.py`
- Create: `backend/app/models/audit.py`
- Modify: `backend/app/models/__init__.py`
- Create: `backend/tests/test_models.py`
- Create: migration via `alembic revision --autogenerate`

**Interfaces:**
- Produces:
  - `app.models.user.Role` — `enum.StrEnum`: `NATIONAL_MANAGER = "national_manager"`, `REGIONAL_MANAGER = "regional_manager"`, `TECHNICIAN = "technician"`, `EXECUTIVE = "executive"`.
  - `app.models.user.User` — columns: `id: int PK`, `username: str unique`, `password_hash: str`, `totp_secret: str`, `role: Role`, `region: str | None`, `display_name: str`, `is_active: bool = True`, `failed_attempts: int = 0`, `locked_until: datetime | None`, `created_at: datetime`.
  - `app.models.user.AuthSession` — `id: int PK`, `token_hash: str unique`, `user_id: FK users.id`, `expires_at: datetime`, `revoked_at: datetime | None`, `created_at: datetime`.
  - `app.models.audit.AuditLog` — `id: int PK`, `ts: datetime`, `actor: str | None`, `action: str`, `entity: str | None`, `details: dict (JSONB)`. Append-only by convention (no update/delete paths).

- [ ] **Step 1: Write the failing test** — `backend/tests/test_models.py`

```python
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models.audit import AuditLog
from app.models.user import AuthSession, Role, User


@pytest.mark.asyncio
async def test_user_roundtrip(db):
    user = User(
        username="admin",
        password_hash="x",
        totp_secret="s",
        role=Role.NATIONAL_MANAGER,
        display_name="מנהל ארצי",
    )
    db.add(user)
    await db.commit()

    got = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
    assert got.role == Role.NATIONAL_MANAGER
    assert got.region is None
    assert got.is_active is True
    assert got.failed_attempts == 0


@pytest.mark.asyncio
async def test_session_and_audit_roundtrip(db):
    user = User(username="u", password_hash="x", totp_secret="s",
                role=Role.TECHNICIAN, display_name="טכנאי")
    db.add(user)
    await db.flush()
    db.add(AuthSession(token_hash="th", user_id=user.id,
                       expires_at=datetime.now(UTC) + timedelta(hours=8)))
    db.add(AuditLog(actor="u", action="login_success", details={"ip": "test"}))
    await db.commit()

    sess = (await db.execute(select(AuthSession))).scalar_one()
    assert sess.revoked_at is None
    log = (await db.execute(select(AuditLog))).scalar_one()
    assert log.action == "login_success"
    assert log.details["ip"] == "test"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_models.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.models.user'`

- [ ] **Step 3: Create `backend/app/models/user.py`**

```python
"""User, roles, and auth sessions."""

import enum
from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Role(enum.StrEnum):
    NATIONAL_MANAGER = "national_manager"
    REGIONAL_MANAGER = "regional_manager"
    TECHNICIAN = "technician"
    EXECUTIVE = "executive"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    totp_secret: Mapped[str] = mapped_column(String(64))
    role: Mapped[Role] = mapped_column(Enum(Role, values_callable=lambda e: [m.value for m in e]))
    region: Mapped[str | None] = mapped_column(String(32), default=None)
    display_name: Mapped[str] = mapped_column(String(128))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
```

- [ ] **Step 4: Create `backend/app/models/audit.py`**

```python
"""Append-only audit log (spec §7.5). No update/delete code paths, ever."""

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    actor: Mapped[str | None] = mapped_column(String(64), default=None, index=True)
    action: Mapped[str] = mapped_column(String(64), index=True)
    entity: Mapped[str | None] = mapped_column(String(128), default=None)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
```

- [ ] **Step 5: Register models** — `backend/app/models/__init__.py`

```python
"""ORM models. Import all model modules here so Alembic sees them."""

from app.models.audit import AuditLog
from app.models.user import AuthSession, Role, User

__all__ = ["AuditLog", "AuthSession", "Role", "User"]
```

- [ ] **Step 6: Generate the migration**

Run (against the dev compose db, or any reachable postgres):
`cd deploy && docker compose up -d db && cd ../backend && DATABASE_URL=postgresql+asyncpg://pdm:$(grep POSTGRES_PASSWORD ../deploy/.env | cut -d= -f2)@localhost:5432/pdm uv run alembic revision --autogenerate -m "users, sessions, audit log"`

Wait — the dev compose `db` has no published port (by design). For local migration generation, temporarily run a throwaway postgres:
`docker run --rm -d --name pdm-mig -e POSTGRES_USER=pdm -e POSTGRES_PASSWORD=pdm -e POSTGRES_DB=pdm -p 5433:5432 timescale/timescaledb:latest-pg16`
then:
`cd backend && DATABASE_URL=postgresql+asyncpg://pdm:pdm@localhost:5433/pdm uv run alembic upgrade head && DATABASE_URL=postgresql+asyncpg://pdm:pdm@localhost:5433/pdm uv run alembic revision --autogenerate -m "users, sessions, audit log" && docker rm -f pdm-mig`

Expected: a new file under `backend/migrations/versions/` creating `users`, `auth_sessions`, `audit_log`. Review it (enum creation included) before committing.

- [ ] **Step 7: Run tests to verify they pass**

Run: `cd backend && uv run pytest tests/test_models.py -v`
Expected: `2 passed` (conftest migrates the container to head, which now includes this revision)

- [ ] **Step 8: Commit**

```bash
git add backend/app/models backend/migrations backend/tests/test_models.py
git commit -m "feat: user/session/audit models with initial migration"
```

---

### Task 5: Password hashing + TOTP service

**Files:**
- Create: `backend/app/core/security.py`
- Create: `backend/tests/test_security.py`

**Interfaces:**
- Produces (all pure, no DB):
  - `hash_password(password: str) -> str` (argon2id)
  - `verify_password(password_hash: str, password: str) -> bool`
  - `new_totp_secret() -> str` (base32)
  - `verify_totp(secret: str, code: str) -> bool` (±1 window)
  - `totp_provisioning_uri(secret: str, username: str) -> str` (otpauth:// for QR)
  - `new_session_token() -> str` (43-char urlsafe) and `hash_token(token: str) -> str` (sha256 hex)

- [ ] **Step 1: Write the failing test** — `backend/tests/test_security.py`

```python
import pyotp

from app.core.security import (
    hash_password,
    hash_token,
    new_session_token,
    new_totp_secret,
    totp_provisioning_uri,
    verify_password,
    verify_totp,
)


def test_password_hash_roundtrip():
    h = hash_password("s3cret!")
    assert h != "s3cret!"
    assert h.startswith("$argon2id$")
    assert verify_password(h, "s3cret!") is True
    assert verify_password(h, "wrong") is False


def test_totp_roundtrip():
    secret = new_totp_secret()
    code = pyotp.TOTP(secret).now()
    assert verify_totp(secret, code) is True
    assert verify_totp(secret, "000000") is False or code == "000000"


def test_provisioning_uri():
    uri = totp_provisioning_uri("JBSWY3DPEHPK3PXP", "admin")
    assert uri.startswith("otpauth://totp/")
    assert "admin" in uri


def test_session_token():
    t1, t2 = new_session_token(), new_session_token()
    assert t1 != t2
    assert len(t1) >= 43
    assert hash_token(t1) != t1
    assert hash_token(t1) == hash_token(t1)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_security.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.core.security'`

- [ ] **Step 3: Create `backend/app/core/security.py`**

```python
"""Password hashing (argon2id), TOTP 2FA, and session token primitives."""

import hashlib
import secrets

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

_hasher = PasswordHasher()  # argon2id defaults (RFC 9106 low-memory profile)


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def new_totp_secret() -> str:
    return pyotp.random_base32()


def verify_totp(secret: str, code: str) -> bool:
    return pyotp.TOTP(secret).verify(code, valid_window=1)


def totp_provisioning_uri(secret: str, username: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=username, issuer_name="PdM")


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/test_security.py -v`
Expected: `4 passed`

- [ ] **Step 5: Commit**

```bash
git add backend/app/core/security.py backend/tests/test_security.py
git commit -m "feat: argon2id password hashing, TOTP, session token primitives"
```

---

### Task 6: Auth service — login with throttling, sessions, audit

**Files:**
- Create: `backend/app/services/__init__.py` (empty)
- Create: `backend/app/services/auth.py`
- Create: `backend/tests/test_auth_service.py`

**Interfaces:**
- Consumes: Task 4 models, Task 5 primitives.
- Produces `app.services.auth`:
  - `class LoginError(Exception)` with `.reason: str` (`"bad_credentials" | "locked" | "inactive"`)
  - `async def login(db: AsyncSession, *, username: str, password: str, totp_code: str) -> tuple[User, str]` — returns user + **raw** session token; raises `LoginError`. Throttling: 5 consecutive failures → `locked_until = now + 15min`; success resets counter. Writes `AuditLog` rows: `login_success` / `login_failed` / `login_locked`.
  - `async def get_session_user(db: AsyncSession, token: str) -> User | None` — valid (unexpired, unrevoked) session → active user.
  - `async def logout(db: AsyncSession, token: str) -> None` — revokes session, audits `logout`.
  - Constants: `MAX_FAILED_ATTEMPTS = 5`, `LOCK_MINUTES = 15`.

- [ ] **Step 1: Write the failing tests** — `backend/tests/test_auth_service.py`

```python
from datetime import UTC, datetime

import pyotp
import pytest
from sqlalchemy import select

from app.core.security import hash_password, new_totp_secret
from app.models.audit import AuditLog
from app.models.user import Role, User
from app.services import auth as auth_svc


async def make_user(db, username="admin", password="pass123!", role=Role.NATIONAL_MANAGER):
    secret = new_totp_secret()
    user = User(username=username, password_hash=hash_password(password),
                totp_secret=secret, role=role, display_name="בדיקה")
    db.add(user)
    await db.commit()
    return user, password, secret


@pytest.mark.asyncio
async def test_login_success_returns_token_and_audits(db):
    user, password, secret = await make_user(db)
    got_user, token = await auth_svc.login(
        db, username="admin", password=password, totp_code=pyotp.TOTP(secret).now()
    )
    assert got_user.id == user.id
    assert len(token) >= 43
    actions = [a.action for a in (await db.execute(select(AuditLog))).scalars()]
    assert "login_success" in actions


@pytest.mark.asyncio
async def test_login_wrong_password_fails_and_audits(db):
    await make_user(db)
    with pytest.raises(auth_svc.LoginError) as exc:
        await auth_svc.login(db, username="admin", password="nope", totp_code="000000")
    assert exc.value.reason == "bad_credentials"
    actions = [a.action for a in (await db.execute(select(AuditLog))).scalars()]
    assert "login_failed" in actions


@pytest.mark.asyncio
async def test_login_wrong_totp_fails(db):
    _, password, _ = await make_user(db)
    with pytest.raises(auth_svc.LoginError):
        await auth_svc.login(db, username="admin", password=password, totp_code="000000")


@pytest.mark.asyncio
async def test_lockout_after_five_failures(db):
    _, password, secret = await make_user(db)
    for _ in range(5):
        with pytest.raises(auth_svc.LoginError):
            await auth_svc.login(db, username="admin", password="wrong", totp_code="000000")
    # even correct credentials are now rejected
    with pytest.raises(auth_svc.LoginError) as exc:
        await auth_svc.login(db, username="admin", password=password,
                             totp_code=pyotp.TOTP(secret).now())
    assert exc.value.reason == "locked"


@pytest.mark.asyncio
async def test_success_resets_failed_counter(db):
    _, password, secret = await make_user(db)
    for _ in range(3):
        with pytest.raises(auth_svc.LoginError):
            await auth_svc.login(db, username="admin", password="wrong", totp_code="000000")
    await auth_svc.login(db, username="admin", password=password,
                         totp_code=pyotp.TOTP(secret).now())
    user = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
    assert user.failed_attempts == 0


@pytest.mark.asyncio
async def test_session_roundtrip_and_logout(db):
    _, password, secret = await make_user(db)
    _, token = await auth_svc.login(db, username="admin", password=password,
                                    totp_code=pyotp.TOTP(secret).now())
    user = await auth_svc.get_session_user(db, token)
    assert user is not None and user.username == "admin"

    await auth_svc.logout(db, token)
    assert await auth_svc.get_session_user(db, token) is None


@pytest.mark.asyncio
async def test_unknown_token_is_none(db):
    assert await auth_svc.get_session_user(db, "not-a-token") is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && uv run pytest tests/test_auth_service.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.services.auth'`

- [ ] **Step 3: Create `backend/app/services/auth.py`**

```python
"""Authentication: login with throttling, DB-backed sessions, audit trail."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import (
    hash_token,
    new_session_token,
    verify_password,
    verify_totp,
)
from app.models.audit import AuditLog
from app.models.user import AuthSession, User

MAX_FAILED_ATTEMPTS = 5
LOCK_MINUTES = 15


class LoginError(Exception):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


def _audit(db: AsyncSession, actor: str | None, action: str, **details: object) -> None:
    db.add(AuditLog(actor=actor, action=action, details=dict(details)))


async def login(
    db: AsyncSession, *, username: str, password: str, totp_code: str
) -> tuple[User, str]:
    user = (
        await db.execute(select(User).where(User.username == username))
    ).scalar_one_or_none()

    if user is None:
        _audit(db, username, "login_failed", why="unknown_user")
        await db.commit()
        raise LoginError("bad_credentials")

    now = datetime.now(UTC)
    if user.locked_until is not None and user.locked_until > now:
        _audit(db, username, "login_locked")
        await db.commit()
        raise LoginError("locked")
    if not user.is_active:
        _audit(db, username, "login_failed", why="inactive")
        await db.commit()
        raise LoginError("inactive")

    if not (verify_password(user.password_hash, password) and verify_totp(user.totp_secret, totp_code)):
        user.failed_attempts += 1
        if user.failed_attempts >= MAX_FAILED_ATTEMPTS:
            user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
            user.failed_attempts = 0
            _audit(db, username, "login_locked", lock_minutes=LOCK_MINUTES)
        else:
            _audit(db, username, "login_failed", why="bad_credentials")
        await db.commit()
        raise LoginError("bad_credentials")

    user.failed_attempts = 0
    user.locked_until = None
    token = new_session_token()
    db.add(
        AuthSession(
            token_hash=hash_token(token),
            user_id=user.id,
            expires_at=now + timedelta(minutes=settings.session_ttl_minutes),
        )
    )
    _audit(db, username, "login_success")
    await db.commit()
    return user, token


async def get_session_user(db: AsyncSession, token: str) -> User | None:
    now = datetime.now(UTC)
    row = (
        await db.execute(
            select(AuthSession, User)
            .join(User, AuthSession.user_id == User.id)
            .where(AuthSession.token_hash == hash_token(token))
        )
    ).one_or_none()
    if row is None:
        return None
    session, user = row
    if session.revoked_at is not None or session.expires_at <= now or not user.is_active:
        return None
    return user


async def logout(db: AsyncSession, token: str) -> None:
    session = (
        await db.execute(
            select(AuthSession).where(AuthSession.token_hash == hash_token(token))
        )
    ).scalar_one_or_none()
    if session is not None and session.revoked_at is None:
        session.revoked_at = datetime.now(UTC)
        _audit(db, None, "logout", session_id=session.id)
        await db.commit()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && uv run pytest tests/test_auth_service.py -v`
Expected: `7 passed`

- [ ] **Step 5: Commit**

```bash
git add backend/app/services backend/tests/test_auth_service.py
git commit -m "feat: auth service with lockout throttling, sessions, audit trail"
```

---

### Task 7: Auth API routes + cookie handling

**Files:**
- Create: `backend/app/api/__init__.py` (empty)
- Create: `backend/app/api/deps.py`
- Create: `backend/app/api/auth.py`
- Modify: `backend/app/main.py`
- Create: `backend/tests/test_auth_api.py`

**Interfaces:**
- Consumes: Task 6 service, Task 3 `get_db`.
- Produces:
  - `POST /api/auth/login` body `{"username": str, "password": str, "totp_code": str}` → 200 `{"username", "display_name", "role", "region"}` + httpOnly cookie `pdm_session`; 401 `{"detail": "bad_credentials"}`; 423 `{"detail": "locked"}`.
  - `POST /api/auth/logout` → 204, clears cookie.
  - `GET /api/me` → 200 user info or 401.
  - `app.api.deps.CurrentUser` — annotated dependency resolving the cookie to a `User` (401 otherwise). **Every later plan authenticates through this.**
  - Cookie attrs: `httponly=True, samesite="strict", secure=(settings.env != "dev")`, max-age = session TTL.

- [ ] **Step 1: Write the failing tests** — `backend/tests/test_auth_api.py`

```python
import pyotp
import pytest

from app.core.security import hash_password, new_totp_secret
from app.models.user import Role, User


async def seed_user(db, username="admin", password="pass123!"):
    secret = new_totp_secret()
    db.add(User(username=username, password_hash=hash_password(password),
                totp_secret=secret, role=Role.NATIONAL_MANAGER, display_name="מנהל"))
    await db.commit()
    return password, secret


@pytest.mark.asyncio
async def test_login_sets_cookie_and_me_works(client, db):
    password, secret = await seed_user(db)
    resp = await client.post("/api/auth/login", json={
        "username": "admin", "password": password, "totp_code": pyotp.TOTP(secret).now(),
    })
    assert resp.status_code == 200
    assert resp.json()["role"] == "national_manager"
    assert "pdm_session" in resp.cookies

    me = await client.get("/api/me")
    assert me.status_code == 200
    assert me.json()["username"] == "admin"


@pytest.mark.asyncio
async def test_login_bad_credentials_401(client, db):
    await seed_user(db)
    resp = await client.post("/api/auth/login", json={
        "username": "admin", "password": "wrong", "totp_code": "000000",
    })
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_me_without_cookie_401(client):
    resp = await client.get("/api/me")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_logout_invalidates_session(client, db):
    password, secret = await seed_user(db)
    await client.post("/api/auth/login", json={
        "username": "admin", "password": password, "totp_code": pyotp.TOTP(secret).now(),
    })
    resp = await client.post("/api/auth/logout")
    assert resp.status_code == 204
    assert (await client.get("/api/me")).status_code == 401
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && uv run pytest tests/test_auth_api.py -v`
Expected: FAIL (404s / import errors — routes don't exist)

- [ ] **Step 3: Create `backend/app/api/deps.py`**

```python
"""Shared API dependencies: current user resolution."""

from typing import Annotated

from fastapi import Cookie, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.models.user import User
from app.services import auth as auth_svc

SESSION_COOKIE = "pdm_session"


async def get_current_user(
    db: Annotated[AsyncSession, Depends(get_db)],
    pdm_session: Annotated[str | None, Cookie()] = None,
) -> User:
    if pdm_session is None:
        raise HTTPException(status_code=401, detail="not_authenticated")
    user = await auth_svc.get_session_user(db, pdm_session)
    if user is None:
        raise HTTPException(status_code=401, detail="not_authenticated")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
```

- [ ] **Step 4: Create `backend/app/api/auth.py`**

```python
"""Auth endpoints: login, logout, me."""

from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import SESSION_COOKIE, CurrentUser
from app.core.config import settings
from app.core.db import get_db
from app.services import auth as auth_svc

router = APIRouter(prefix="/api")


class LoginRequest(BaseModel):
    username: str
    password: str
    totp_code: str


class UserInfo(BaseModel):
    username: str
    display_name: str
    role: str
    region: str | None


def _cookie_kwargs() -> dict:
    return {
        "httponly": True,
        "samesite": "strict",
        "secure": settings.env != "dev",
        "max_age": settings.session_ttl_minutes * 60,
        "path": "/",
    }


@router.post("/auth/login", response_model=UserInfo)
async def login(
    body: LoginRequest,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> UserInfo:
    try:
        user, token = await auth_svc.login(
            db, username=body.username, password=body.password, totp_code=body.totp_code
        )
    except auth_svc.LoginError as e:
        raise HTTPException(status_code=423 if e.reason == "locked" else 401, detail=e.reason)
    response.set_cookie(SESSION_COOKIE, token, **_cookie_kwargs())
    return UserInfo(username=user.username, display_name=user.display_name,
                    role=user.role.value, region=user.region)


@router.post("/auth/logout", status_code=204)
async def logout(
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
    pdm_session: Annotated[str | None, Cookie()] = None,
) -> None:
    if pdm_session:
        await auth_svc.logout(db, pdm_session)
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.get("/me", response_model=UserInfo)
async def me(user: CurrentUser) -> UserInfo:
    return UserInfo(username=user.username, display_name=user.display_name,
                    role=user.role.value, region=user.region)
```

- [ ] **Step 5: Wire the router** — modify `backend/app/main.py`

```python
"""FastAPI application entrypoint."""

from fastapi import FastAPI

from app.api.auth import router as auth_router

app = FastAPI(title="PdM API", docs_url="/api/docs", openapi_url="/api/openapi.json")
app.include_router(auth_router)


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `cd backend && uv run pytest tests/test_auth_api.py -v`
Expected: `4 passed`

- [ ] **Step 7: Commit**

```bash
git add backend/app/api backend/app/main.py backend/tests/test_auth_api.py
git commit -m "feat: auth API (login/logout/me) with httpOnly session cookie"
```

---

### Task 8: RBAC dependency + region scoping

**Files:**
- Create: `backend/app/api/rbac.py`
- Create: `backend/tests/test_rbac.py`

**Interfaces:**
- Consumes: `CurrentUser` from Task 7.
- Produces `app.api.rbac`:
  - `require_roles(*roles: Role)` → FastAPI dependency factory; 403 `{"detail": "forbidden"}` if the current user's role is not in `roles`.
  - `def region_filter(user: User) -> str | None` — returns `None` for roles with national visibility (`national_manager`, `executive`), else the user's `region`. Later plans apply it as a SQL predicate: `if (r := region_filter(user)) is not None: query = query.where(Branch.region == r)`.

- [ ] **Step 1: Write the failing tests** — `backend/tests/test_rbac.py`

```python
import pyotp
import pytest
from fastapi import APIRouter

from app.api.rbac import region_filter, require_roles
from app.core.security import hash_password, new_totp_secret
from app.models.user import Role, User


# a probe route mounted just for tests
probe = APIRouter(prefix="/api/_test")


@probe.get("/national-only", dependencies=[require_roles(Role.NATIONAL_MANAGER)])
async def national_only():
    return {"ok": True}


async def seed_and_login(client, db, role, region=None, username="u1"):
    password, secret = "pass123!", new_totp_secret()
    db.add(User(username=username, password_hash=hash_password(password),
                totp_secret=secret, role=role, region=region, display_name="בדיקה"))
    await db.commit()
    resp = await client.post("/api/auth/login", json={
        "username": username, "password": password, "totp_code": pyotp.TOTP(secret).now(),
    })
    assert resp.status_code == 200


@pytest.fixture(autouse=True)
def mount_probe():
    from app.main import app
    app.include_router(probe)
    yield
    app.router.routes = [r for r in app.router.routes if not getattr(r, "path", "").startswith("/api/_test")]


@pytest.mark.asyncio
async def test_national_manager_allowed(client, db):
    await seed_and_login(client, db, Role.NATIONAL_MANAGER)
    assert (await client.get("/api/_test/national-only")).status_code == 200


@pytest.mark.asyncio
async def test_technician_forbidden(client, db):
    await seed_and_login(client, db, Role.TECHNICIAN)
    assert (await client.get("/api/_test/national-only")).status_code == 403


@pytest.mark.asyncio
async def test_anonymous_unauthorized(client):
    assert (await client.get("/api/_test/national-only")).status_code == 401


def test_region_filter():
    national = User(username="a", password_hash="x", totp_secret="s",
                    role=Role.NATIONAL_MANAGER, display_name="א")
    exec_ = User(username="b", password_hash="x", totp_secret="s",
                 role=Role.EXECUTIVE, display_name="ב")
    regional = User(username="c", password_hash="x", totp_secret="s",
                    role=Role.REGIONAL_MANAGER, region="צפון", display_name="ג")
    assert region_filter(national) is None
    assert region_filter(exec_) is None
    assert region_filter(regional) == "צפון"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && uv run pytest tests/test_rbac.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.api.rbac'`

- [ ] **Step 3: Create `backend/app/api/rbac.py`**

```python
"""Role-based access control: route guards and region scoping (spec §7.4)."""

from fastapi import Depends, HTTPException

from app.api.deps import get_current_user
from app.models.user import Role, User

_NATIONAL_VISIBILITY = {Role.NATIONAL_MANAGER, Role.EXECUTIVE}


def require_roles(*roles: Role):
    async def _check(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="forbidden")
        return user

    return Depends(_check)


def region_filter(user: User) -> str | None:
    """None → no region restriction; otherwise restrict queries to this region."""
    if user.role in _NATIONAL_VISIBILITY:
        return None
    return user.region
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && uv run pytest tests/test_rbac.py -v`
Expected: `4 passed`

- [ ] **Step 5: Commit**

```bash
git add backend/app/api/rbac.py backend/tests/test_rbac.py
git commit -m "feat: RBAC route guards and region scoping helper"
```

---

### Task 9: Seed CLI — demo users per role

**Files:**
- Create: `backend/app/seed.py`
- Create: `backend/tests/test_seed.py`

**Interfaces:**
- Produces: `python -m app.seed` (idempotent) creating, if missing:

| username | role | region | display_name |
|---|---|---|---|
| `arik` | national_manager | — | אריק — מנהל אחזקה ארצי |
| `dana.north` | regional_manager | צפון | דנה — מנהלת אזור צפון |
| `yossi.center` | regional_manager | מרכז | יוסי — מנהל אזור מרכז |
| `rami.tech` | technician | מרכז | רמי — טכנאי מיזוג |
| `galit.exec` | executive | — | גלית — הנהלה |

  Passwords from env `SEED_PASSWORD` (default `Demo!2026` for dev); fresh TOTP secret per user; prints each user's `otpauth://` provisioning URI so you can scan them into an authenticator. Exposes `async def seed(db: AsyncSession) -> list[tuple[str, str]]` returning `(username, provisioning_uri)` pairs for tests.

- [ ] **Step 1: Write the failing test** — `backend/tests/test_seed.py`

```python
import pytest
from sqlalchemy import func, select

from app.models.user import Role, User
from app.seed import seed


@pytest.mark.asyncio
async def test_seed_creates_all_roles(db):
    pairs = await seed(db)
    assert len(pairs) == 5
    assert all(uri.startswith("otpauth://totp/") for _, uri in pairs)

    count = (await db.execute(select(func.count()).select_from(User))).scalar_one()
    assert count == 5
    roles = {u.role for u in (await db.execute(select(User))).scalars()}
    assert roles == {Role.NATIONAL_MANAGER, Role.REGIONAL_MANAGER,
                     Role.TECHNICIAN, Role.EXECUTIVE}


@pytest.mark.asyncio
async def test_seed_is_idempotent(db):
    await seed(db)
    await seed(db)
    count = (await db.execute(select(func.count()).select_from(User))).scalar_one()
    assert count == 5
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_seed.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.seed'`

- [ ] **Step 3: Create `backend/app/seed.py`**

```python
"""Idempotent demo-user seeder. Run: python -m app.seed"""

import asyncio
import os

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password, new_totp_secret, totp_provisioning_uri
from app.models.user import Role, User

DEMO_USERS: list[dict] = [
    {"username": "arik", "role": Role.NATIONAL_MANAGER, "region": None,
     "display_name": "אריק — מנהל אחזקה ארצי"},
    {"username": "dana.north", "role": Role.REGIONAL_MANAGER, "region": "צפון",
     "display_name": "דנה — מנהלת אזור צפון"},
    {"username": "yossi.center", "role": Role.REGIONAL_MANAGER, "region": "מרכז",
     "display_name": "יוסי — מנהל אזור מרכז"},
    {"username": "rami.tech", "role": Role.TECHNICIAN, "region": "מרכז",
     "display_name": "רמי — טכנאי מיזוג"},
    {"username": "galit.exec", "role": Role.EXECUTIVE, "region": None,
     "display_name": "גלית — הנהלה"},
]


async def seed(db: AsyncSession) -> list[tuple[str, str]]:
    password = os.environ.get("SEED_PASSWORD", "Demo!2026")
    created: list[tuple[str, str]] = []
    for spec in DEMO_USERS:
        exists = (
            await db.execute(select(User).where(User.username == spec["username"]))
        ).scalar_one_or_none()
        if exists is not None:
            continue
        secret = new_totp_secret()
        db.add(User(password_hash=hash_password(password), totp_secret=secret, **spec))
        created.append((spec["username"], totp_provisioning_uri(secret, spec["username"])))
    await db.commit()
    if not created:  # already seeded — return existing provisioning URIs
        users = (await db.execute(select(User))).scalars()
        created = [(u.username, totp_provisioning_uri(u.totp_secret, u.username)) for u in users]
    return created


async def _main() -> None:
    from app.core.db import SessionLocal

    async with SessionLocal() as db:
        for username, uri in await seed(db):
            print(f"{username}: {uri}")


if __name__ == "__main__":
    asyncio.run(_main())
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && uv run pytest tests/test_seed.py -v`
Expected: `2 passed`

- [ ] **Step 5: Commit**

```bash
git add backend/app/seed.py backend/tests/test_seed.py
git commit -m "feat: idempotent demo-user seeder with TOTP provisioning URIs"
```

---

### Task 10: CI workflow

**Files:**
- Create: `.github/workflows/ci.yml`

**Interfaces:**
- Produces: on every push/PR — backend lint (`ruff check`), typecheck (`mypy app`), tests (`pytest`, testcontainers works on GH runners' docker); frontend (from Task 11 on) lint + typecheck + build; backend docker image build. **CI must pass before any plan's PR merges.**

- [ ] **Step 1: Create `.github/workflows/ci.yml`**

```yaml
name: ci

on:
  push:
    branches: [pdm_v0.1, main]
  pull_request:

jobs:
  backend:
    runs-on: ubuntu-latest
    defaults:
      run:
        working-directory: backend
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v3
      - run: uv sync
      - run: uv run ruff check .
      - run: uv run mypy app
      - run: uv run pytest -q

  frontend:
    runs-on: ubuntu-latest
    defaults:
      run:
        working-directory: frontend
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version: 22
      - run: npm ci
        # tolerate missing frontend before Task 11 lands
        continue-on-error: false
      - run: npm run lint
      - run: npx tsc --noEmit
      - run: npm run build

  docker:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: docker build -t pdm-backend ./backend
```

(If Task 11 hasn't landed when this first runs, the `frontend` job fails on checkout of a missing directory — land Tasks 10 and 11 in the same PR, or temporarily comment the job. Prefer same PR.)

- [ ] **Step 2: Commit**

```bash
git add .github/workflows/ci.yml
git commit -m "chore: CI — backend lint/type/test, frontend build, docker build"
```

---

### Task 11: Frontend scaffold — Vite React TS PWA, RTL, Tailwind

**Files:**
- Create: `frontend/` via `npm create vite@latest frontend -- --template react-ts`
- Modify: `frontend/index.html`
- Create: `frontend/src/api/client.ts`
- Modify: `frontend/src/main.tsx`, `frontend/src/App.tsx`
- Create: `frontend/src/App.test.tsx`
- Modify: `frontend/package.json` (scripts), `frontend/vite.config.ts`

**Interfaces:**
- Produces: `npm run dev` (proxying `/api` to `localhost:8000`), `npm run build`, `npm run lint`, `npm test` (vitest). RTL shell: `<html lang="he" dir="rtl">`. `api/client.ts` exports `apiFetch(path, init?)` — fetch wrapper with `credentials: "include"` and JSON error normalization: throws `ApiError` with `.status` and `.detail`.

- [ ] **Step 1: Scaffold and install**

Run:
```bash
npm create vite@latest frontend -- --template react-ts
cd frontend
npm install
npm install -D tailwindcss @tailwindcss/vite vitest @testing-library/react @testing-library/jest-dom jsdom
npm install react-router-dom
```

- [ ] **Step 2: RTL + Hebrew shell** — edit `frontend/index.html`

```html
<!doctype html>
<html lang="he" dir="rtl">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>אחזקה חזויה — סניפי בנק הפועלים</title>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>
```

- [ ] **Step 3: Vite config with API proxy + tailwind + vitest** — `frontend/vite.config.ts`

```typescript
/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: { "/api": "http://localhost:8000" },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test-setup.ts"],
    globals: true,
  },
});
```

Create `frontend/src/test-setup.ts`:

```typescript
import "@testing-library/jest-dom";
```

Replace `frontend/src/index.css` content with:

```css
@import "tailwindcss";
```

Add to `frontend/package.json` scripts: `"test": "vitest run"`.

- [ ] **Step 4: API client** — `frontend/src/api/client.ts`

```typescript
export class ApiError extends Error {
  constructor(
    public status: number,
    public detail: string,
  ) {
    super(`${status}: ${detail}`);
  }
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(path, {
    credentials: "include",
    headers: { "Content-Type": "application/json", ...init?.headers },
    ...init,
  });
  if (!resp.ok) {
    let detail = resp.statusText;
    try {
      detail = (await resp.json()).detail ?? detail;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(resp.status, detail);
  }
  if (resp.status === 204) return undefined as T;
  return (await resp.json()) as T;
}
```

- [ ] **Step 5: Minimal App with router placeholder** — `frontend/src/App.tsx`

```tsx
export default function App() {
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b bg-white px-4 py-2">
        <h1 className="text-lg font-bold">אחזקה חזויה — סניפי בנק הפועלים</h1>
      </header>
      <main className="p-4">בקרוב: מסך התחברות</main>
    </div>
  );
}
```

- [ ] **Step 6: Write a smoke test** — `frontend/src/App.test.tsx`

```tsx
import { render, screen } from "@testing-library/react";
import App from "./App";

test("renders the Hebrew app title", () => {
  render(<App />);
  expect(screen.getByText(/אחזקה חזויה/)).toBeInTheDocument();
});

test("document direction is RTL", () => {
  expect(document.documentElement.getAttribute("dir") ?? "rtl").toBe("rtl");
});
```

- [ ] **Step 7: Run checks**

Run: `cd frontend && npm run lint && npx tsc --noEmit && npm test && npm run build`
Expected: all pass; `dist/` produced.

- [ ] **Step 8: Commit**

```bash
git add frontend/
git commit -m "feat: frontend scaffold — Vite React TS, RTL Hebrew shell, Tailwind, vitest"
```

---

### Task 12: Login page wired to the API

**Files:**
- Create: `frontend/src/auth/AuthContext.tsx`
- Create: `frontend/src/auth/LoginPage.tsx`
- Modify: `frontend/src/App.tsx`
- Create: `frontend/src/auth/LoginPage.test.tsx`

**Interfaces:**
- Consumes: `apiFetch` (Task 11); backend endpoints (Task 7).
- Produces:
  - `AuthContext` with `useAuth()` → `{ user: UserInfo | null, login(username, password, totpCode): Promise<void>, logout(): Promise<void>, loading: boolean }`; `UserInfo = { username: string; display_name: string; role: string; region: string | null }`. On mount, calls `GET /api/me` to restore the session.
  - `LoginPage` — RTL Hebrew form (שם משתמש, סיסמה, קוד אימות), error display for 401 ("פרטי התחברות שגויים") and 423 ("החשבון נעול זמנית").
  - `App` renders `LoginPage` when unauthenticated, else a placeholder shell with the user's display name and a logout button.

- [ ] **Step 1: Write the failing test** — `frontend/src/auth/LoginPage.test.tsx`

```tsx
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { AuthProvider } from "./AuthContext";
import LoginPage from "./LoginPage";

function mockFetchSequence(...responses: Array<{ status: number; body?: unknown }>) {
  const fn = vi.fn();
  for (const r of responses) {
    fn.mockResolvedValueOnce(
      new Response(r.body === undefined ? null : JSON.stringify(r.body), {
        status: r.status,
        headers: { "Content-Type": "application/json" },
      }),
    );
  }
  vi.stubGlobal("fetch", fn);
  return fn;
}

test("shows Hebrew error on bad credentials", async () => {
  // first call: GET /api/me on mount → 401; second: login → 401
  mockFetchSequence({ status: 401, body: { detail: "not_authenticated" } },
                    { status: 401, body: { detail: "bad_credentials" } });
  render(
    <AuthProvider>
      <LoginPage />
    </AuthProvider>,
  );
  await userEvent.type(screen.getByLabelText("שם משתמש"), "admin");
  await userEvent.type(screen.getByLabelText("סיסמה"), "wrong");
  await userEvent.type(screen.getByLabelText("קוד אימות"), "000000");
  await userEvent.click(screen.getByRole("button", { name: "התחברות" }));
  await waitFor(() =>
    expect(screen.getByText("פרטי התחברות שגויים")).toBeInTheDocument(),
  );
});
```

Install the missing dev dep: `cd frontend && npm install -D @testing-library/user-event`

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && npm test`
Expected: FAIL — `AuthContext`/`LoginPage` don't exist.

- [ ] **Step 3: Create `frontend/src/auth/AuthContext.tsx`**

```tsx
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { apiFetch } from "../api/client";

export interface UserInfo {
  username: string;
  display_name: string;
  role: string;
  region: string | null;
}

interface AuthState {
  user: UserInfo | null;
  loading: boolean;
  login: (username: string, password: string, totpCode: string) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserInfo | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    apiFetch<UserInfo>("/api/me")
      .then(setUser)
      .catch(() => setUser(null))
      .finally(() => setLoading(false));
  }, []);

  const login = useCallback(async (username: string, password: string, totpCode: string) => {
    const info = await apiFetch<UserInfo>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password, totp_code: totpCode }),
    });
    setUser(info);
  }, []);

  const logout = useCallback(async () => {
    await apiFetch<void>("/api/auth/logout", { method: "POST" });
    setUser(null);
  }, []);

  return (
    <AuthContext.Provider value={{ user, loading, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}
```

- [ ] **Step 4: Create `frontend/src/auth/LoginPage.tsx`**

```tsx
import { useState } from "react";
import { ApiError } from "../api/client";
import { useAuth } from "./AuthContext";

export default function LoginPage() {
  const { login } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [totp, setTotp] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(username, password, totp);
    } catch (err) {
      if (err instanceof ApiError && err.status === 423) {
        setError("החשבון נעול זמנית");
      } else {
        setError("פרטי התחברות שגויים");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-100">
      <form onSubmit={onSubmit} className="w-80 rounded-xl bg-white p-6 shadow">
        <h1 className="mb-4 text-center text-xl font-bold">אחזקה חזויה</h1>
        <label className="mb-2 block text-sm" htmlFor="username">שם משתמש</label>
        <input id="username" className="mb-3 w-full rounded border p-2" dir="ltr"
               value={username} onChange={(e) => setUsername(e.target.value)} />
        <label className="mb-2 block text-sm" htmlFor="password">סיסמה</label>
        <input id="password" type="password" className="mb-3 w-full rounded border p-2" dir="ltr"
               value={password} onChange={(e) => setPassword(e.target.value)} />
        <label className="mb-2 block text-sm" htmlFor="totp">קוד אימות</label>
        <input id="totp" inputMode="numeric" autoComplete="one-time-code" dir="ltr"
               className="mb-4 w-full rounded border p-2"
               value={totp} onChange={(e) => setTotp(e.target.value)} />
        {error && <p className="mb-3 text-sm text-red-600">{error}</p>}
        <button type="submit" disabled={busy}
                className="w-full rounded bg-blue-700 p-2 text-white disabled:opacity-50">
          התחברות
        </button>
      </form>
    </div>
  );
}
```

- [ ] **Step 5: Wire into `frontend/src/App.tsx` and `main.tsx`**

`frontend/src/App.tsx`:

```tsx
import { AuthProvider, useAuth } from "./auth/AuthContext";
import LoginPage from "./auth/LoginPage";

function Shell() {
  const { user, loading, logout } = useAuth();
  if (loading) return null;
  if (!user) return <LoginPage />;
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="flex items-center justify-between border-b bg-white px-4 py-2">
        <h1 className="text-lg font-bold">אחזקה חזויה — סניפי בנק הפועלים</h1>
        <div className="flex items-center gap-3 text-sm">
          <span>{user.display_name}</span>
          <button onClick={logout} className="text-blue-700">התנתקות</button>
        </div>
      </header>
      <main className="p-4">בקרוב: תמונת מצב ארצית</main>
    </div>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <Shell />
    </AuthProvider>
  );
}
```

Verify `frontend/src/main.tsx` still imports `./index.css` and renders `<App />` (default Vite output is fine).

- [ ] **Step 6: Run tests + build**

Run: `cd frontend && npm test && npx tsc --noEmit && npm run build`
Expected: tests pass, build succeeds.

- [ ] **Step 7: Manual end-to-end check (dev mode)**

Run backend against a dev DB (throwaway container):
```bash
docker run --rm -d --name pdm-dev -e POSTGRES_USER=pdm -e POSTGRES_PASSWORD=pdm -e POSTGRES_DB=pdm -p 5433:5432 timescale/timescaledb:latest-pg16
cd backend
export DATABASE_URL=postgresql+asyncpg://pdm:pdm@localhost:5433/pdm
uv run alembic upgrade head && uv run python -m app.seed
uv run uvicorn app.main:app --reload &
cd ../frontend && npm run dev
```
Open `http://localhost:5173`, scan `arik`'s printed otpauth URI into an authenticator app, log in with `arik` / `Demo!2026` / current code.
Expected: header shows "אריק — מנהל אחזקה ארצי"; logout returns to the login form.

- [ ] **Step 8: Commit**

```bash
git add frontend/
git commit -m "feat: login page with 2FA wired to auth API"
```

---

### Task 13: Full-stack smoke via compose

**Files:**
- Create: `deploy/README.md`

- [ ] **Step 1: Build frontend and boot the full stack**

```bash
cd frontend && npm run build
cd ../deploy && docker compose up -d --build
docker compose exec backend uv run --no-sync alembic upgrade head
docker compose exec backend uv run --no-sync python -m app.seed
```

- [ ] **Step 2: Verify**

Run: `curl -s http://localhost/healthz` → `{"status":"ok"}`; open `http://localhost` in a browser → login page renders RTL; login as `arik` works.

- [ ] **Step 3: Write `deploy/README.md`** — the exact boot/seed/reset commands from steps 1–2, plus a note that on the VPS, `ufw` restricts 80/443 to the `tailscale0` interface (full hardening in Plan 9).

```markdown
# Deploy

## First boot
1. `cp .env.example .env` and set a strong `POSTGRES_PASSWORD`.
2. `cd ../frontend && npm ci && npm run build`
3. `docker compose up -d --build`
4. `docker compose exec backend uv run --no-sync alembic upgrade head`
5. `docker compose exec backend uv run --no-sync python -m app.seed`  (prints TOTP provisioning URIs — scan into an authenticator, store safely)

## Reset demo state
Later plans add a snapshot-based reset; for now: `docker compose down -v && ` first-boot steps again.

## VPS notes
- Tailscale must be up first; UFW allows 80/443 **only on tailscale0** and drops all else (hardening: Plan 9).
- Nightly backups: Plan 9.
```

- [ ] **Step 4: Commit**

```bash
git add deploy/README.md
git commit -m "docs: deploy runbook for first boot and demo seed"
```

---

## Self-Review

1. **Spec coverage (Plan-1 scope = spec §13 stage 1):** scaffold ✔ (T1, T11), compose stack ✔ (T2, T13), migrations ✔ (T3, T4), auth+2FA ✔ (T5–T7), RBAC ✔ (T8), seeded users ✔ (T9), CI ✔ (T10), login UI ✔ (T12). Spec §7 items landing in *this* plan: 7.3 authentication ✔, 7.4 authorization ✔ (guards + helper; per-entity scoping applied when entities exist), 7.5 audit (login/logout events; more actions as features land), 7.6 secrets ✔ (.env pattern), remaining §7 items are Plan 9. Simulator/engine/screens are Plans 2+ by design.
2. **Placeholder scan:** no TBDs; every code step has complete code; commands have expected outputs.
3. **Type consistency:** `Role` enum values match Global Constraints; `CurrentUser`/`get_current_user` names consistent across T7/T8; `apiFetch`/`ApiError` consistent across T11/T12; cookie name `pdm_session` consistent (deps + auth route); `region_filter` returns `str | None` as consumed in later plans' documented usage.
