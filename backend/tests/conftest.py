"""Shared test fixtures: containerized TimescaleDB + migrated schema + API client."""

import os
from collections.abc import AsyncIterator, Generator

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from testcontainers.postgres import PostgresContainer

# Set at conftest IMPORT time, not inside a fixture: pytest imports every test
# module during collection (module-level `import app.api.<x>` in test files),
# before any fixture runs — anything that reads ENV at import time (e.g.
# `app.core.ratelimit`'s test-mode gate) needs it set before that collection
# import chain first pulls in `app.*`. conftest.py is always imported first
# for its directory, so this line runs before any sibling test module does.
os.environ["ENV"] = "test"


@pytest.fixture(scope="session")
def db_url() -> Generator[str, None, None]:
    with PostgresContainer("timescale/timescaledb:latest-pg16", driver=None) as pg:
        host, port = pg.get_container_host_ip(), pg.get_exposed_port(5432)
        url = f"postgresql+asyncpg://{pg.username}:{pg.password}@{host}:{port}/{pg.dbname}"

        os.environ["DATABASE_URL"] = url

        from alembic import command
        from alembic.config import Config

        cfg = Config("alembic.ini")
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
                 "and tablename not in ('alembic_version', 'audit_log')")
        )
        names = ", ".join(f'"{t[0]}"' for t in tables)
        if names:
            await conn.execute(text(f"TRUNCATE {names} CASCADE"))
        # `audit_log` is excluded from the blanket TRUNCATE above: migration
        # `b5e05cb2c761` (Plan 9 Task 2b, amended for the task-2 re-review
        # HIGH finding) installs a `BEFORE TRUNCATE ... FOR EACH STATEMENT`
        # guard trigger on it, and a single multi-table `TRUNCATE a, b,
        # audit_log CASCADE` would abort the whole statement (rolling back
        # every table's wipe, not just audit_log's) the moment Postgres hits
        # that trigger. Reset it separately by disabling the table's
        # user-defined triggers for the duration of the truncate — this is
        # the exact "owner can always disable the trigger" residual risk the
        # migration's docstring documents, deliberately exercised here (only
        # in test teardown, never in application code) to keep tests
        # isolated without weakening the guard itself.
        await conn.execute(text("ALTER TABLE audit_log DISABLE TRIGGER USER"))
        await conn.execute(text("TRUNCATE audit_log"))
        await conn.execute(text("ALTER TABLE audit_log ENABLE TRIGGER USER"))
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
    app.dependency_overrides.pop(get_db, None)
