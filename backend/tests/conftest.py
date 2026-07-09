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
