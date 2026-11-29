from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine


def make_engine(url: str, pooler: bool = False, **kwargs) -> AsyncEngine:
    """An async engine. `pooler=True` when `url` points at pgbouncer in transaction mode (ADR-19):
    asyncpg's statement cache is off and every prepared statement gets a unique name, so a statement
    prepared on one server connection is never looked up on another."""
    if pooler:
        url += ("&" if "?" in url else "?") + "prepared_statement_cache_size=0"
        kwargs.setdefault("connect_args", {}).update(
            statement_cache_size=0,
            prepared_statement_name_func=lambda: f"__lt_{uuid.uuid4().hex}__",
        )
    return create_async_engine(url, pool_pre_ping=True, **kwargs)


def engine_for(settings) -> AsyncEngine:
    """The app's engine from Settings (pooled or direct)."""
    return make_engine(settings.database_url, pooler=settings.db_pooler)


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)
