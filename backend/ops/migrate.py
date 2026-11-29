"""db-migrator container (ADR-19): wait for PostgreSQL, apply migrations, apply least-privilege grants,
optionally load the demo data, then exit. Runs as the schema owner; the app never does.

    python -m backend.ops.migrate            # LEARNTRACK_SEED_DEMO=true also seeds the demo users
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path

import asyncpg

from backend.settings import get_settings

GRANTS = Path(__file__).with_name("grants.sql")


async def wait_for_db(dsn: str, timeout: float = 60.0) -> None:
    deadline = time.monotonic() + timeout
    while True:
        try:
            conn = await asyncpg.connect(dsn)
            await conn.close()
            return
        except (OSError, asyncpg.PostgresError) as exc:
            if time.monotonic() > deadline:
                raise SystemExit(f"PostgreSQL not reachable: {exc}") from exc
            await asyncio.sleep(1)


async def apply_grants(dsn: str) -> None:
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute(GRANTS.read_text(encoding="utf-8"))  # a script: simple-query protocol
    finally:
        await conn.close()


def main() -> None:
    settings = get_settings()
    dsn = settings.raw_database_url
    asyncio.run(wait_for_db(dsn))

    from alembic import command
    from alembic.config import Config

    cfg = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    cfg.attributes["database_url"] = settings.database_url
    command.upgrade(cfg, "head")
    print("migrations: at head", flush=True)

    asyncio.run(apply_grants(dsn))
    print("grants: applied", flush=True)

    if os.environ.get("LEARNTRACK_SEED_DEMO", "").lower() in ("1", "true", "yes"):
        from backend.seed import main as seed_main

        asyncio.run(seed_main(reset=False))
        print("demo data: seeded (existing demo users kept)", flush=True)


if __name__ == "__main__":
    sys.exit(main())
