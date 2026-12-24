from __future__ import annotations

import asyncio
import os
from datetime import date

import pytest

# All tests (mock and API) see the same reference date as the fixtures were written for.
TODAY = date(2026, 11, 29)
os.environ["LEARNTRACK_TODAY"] = TODAY.isoformat()

TEST_DB_URL = os.environ.get(
    "LEARNTRACK_TEST_DATABASE_URL", "postgresql+asyncpg://learntrack:learntrack@127.0.0.1:5432/learntrack_test"
)


def _db_reachable(url: str) -> bool:
    from sqlalchemy.ext.asyncio import create_async_engine

    async def probe() -> None:
        engine = create_async_engine(url)
        try:
            async with engine.connect():
                pass
        finally:
            await engine.dispose()

    try:
        asyncio.run(asyncio.wait_for(probe(), timeout=3))
        return True
    except Exception:
        return False


@pytest.fixture(scope="session")
def api_client():
    """FastAPI TestClient on a migrated + seeded test database (skips if Postgres is not running)."""
    if not _db_reachable(TEST_DB_URL):
        if os.environ.get("LEARNTRACK_REQUIRE_SERVICES"):  # CI: a missing database must not pass as "skipped"
            pytest.fail("PostgreSQL test database not reachable.")
        pytest.skip("PostgreSQL test database not reachable; run `docker compose up -d` (see README).")
    from alembic import command
    from alembic.config import Config
    from fastapi.testclient import TestClient

    from backend.api.app import create_app
    from backend.db import make_engine, make_sessionmaker
    from backend.seed import seed
    from backend.settings import Settings

    cfg = Config("alembic.ini")
    cfg.attributes["database_url"] = TEST_DB_URL
    command.upgrade(cfg, "head")

    async def do_seed() -> None:
        engine = make_engine(TEST_DB_URL)
        async with make_sessionmaker(engine)() as s, s.begin():
            await seed(s, reset=True)
        await engine.dispose()

    asyncio.run(do_seed())
    with TestClient(create_app(Settings(database_url=TEST_DB_URL, dev_login=True))) as client:
        yield client
