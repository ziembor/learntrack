"""Job handlers (ADR-17). Each one is idempotent: delivery is at-least-once.

A handler opens its own short transactions; network calls happen outside any transaction.
"""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

import asyncpg
import httpx
from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.domain.alerts import alert_text, alert_threshold
from backend.domain.enums import Currency
from backend.jobs.fx_ecb import SOURCE as ECB_SOURCE
from backend.jobs.fx_ecb import parse_ecb_daily
from backend.jobs.queue import Job
from backend.models import BackgroundJob, Credential, FxRate, Notification
from backend.settings import Settings

log = logging.getLogger("learntrack.jobs")

# Tables REPACK (CONCURRENTLY) can rebuild online: permanent, with a primary key, run outside a transaction.
REPACK_TABLES = ("background_jobs", "notifications")
# UNLOGGED tables are refused by REPACK (CONCURRENTLY) in PG 19; plain VACUUM keeps them tidy.
VACUUM_TABLES = ("auth_sessions", "auth_pending_logins")
KEEP_FINISHED_JOBS = timedelta(days=30)
KEEP_READ_NOTIFICATIONS = timedelta(days=180)


@dataclass
class JobContext:
    sessionmaker: async_sessionmaker[AsyncSession]
    http: httpx.AsyncClient
    settings: Settings
    today: Callable[[], date]
    raw_dsn: str = ""  # plain postgresql:// DSN for statements that must run outside a transaction
    extra: dict[str, Any] = field(default_factory=dict)


Handler = Callable[[JobContext, Job], Awaitable[dict[str, Any]]]


# ---- fx.sync ------------------------------------------------------------------------------------
async def fx_sync(ctx: JobContext, job: Job) -> dict[str, Any]:
    r = await ctx.http.get(ctx.settings.fx_url, follow_redirects=False)
    r.raise_for_status()
    day = parse_ecb_daily(r.content, wanted={c.value for c in Currency})
    async with ctx.sessionmaker() as s, s.begin():
        for ccy, rate in day.per_eur.items():
            stmt = insert(FxRate).values(as_of=day.as_of, currency=ccy, per_eur=rate, source=ECB_SOURCE)
            await s.execute(stmt.on_conflict_do_update(
                index_elements=[FxRate.as_of, FxRate.currency],
                set_={"per_eur": stmt.excluded.per_eur, "source": stmt.excluded.source},
            ))
    return {"as_of": day.as_of.isoformat(), "rates": {k: str(v) for k, v in sorted(day.per_eur.items())}}


# ---- alerts.expiry --------------------------------------------------------------------------------
async def expiry_alerts(ctx: JobContext, job: Job) -> dict[str, Any]:
    today = ctx.today()
    created = 0
    async with ctx.sessionmaker() as s, s.begin():
        rows = await s.scalars(select(Credential).where(Credential.expires.is_not(None),
                                                         Credential.expires >= today))
        for c in rows:
            threshold = alert_threshold(c.expires, today)
            if threshold is None:
                continue
            title, body = alert_text(c.name, c.cert_id, c.expires, today)
            stmt = insert(Notification).values(
                tenant_id=c.tenant_id, user_id=c.user_id, kind="expiry", ref_id=c.id, threshold=threshold,
                title=title, body=body, due_date=c.expires,
            ).on_conflict_do_nothing(constraint="notifications_once").returning(Notification.id)
            created += (await s.scalar(stmt)) is not None
    return {"today": today.isoformat(), "created": created}


# ---- maintenance -----------------------------------------------------------------------------------
async def maintenance(ctx: JobContext, job: Job) -> dict[str, Any]:
    async with ctx.sessionmaker() as s, s.begin():
        jobs = await s.execute(delete(BackgroundJob).where(
            BackgroundJob.status.in_(("done", "dead")),
            BackgroundJob.finished_at < text("now() - :keep").bindparams(keep=KEEP_FINISHED_JOBS)))
        notes = await s.execute(delete(Notification).where(
            Notification.read_at < text("now() - :keep").bindparams(keep=KEEP_READ_NOTIFICATIONS)))
    done: list[str] = []
    if ctx.raw_dsn:
        # REPACK (CONCURRENTLY) and VACUUM refuse to run inside a transaction block: use autocommit asyncpg.
        conn = await asyncpg.connect(ctx.raw_dsn)
        try:
            for table in REPACK_TABLES:
                await conn.execute(f"REPACK (CONCURRENTLY) {table}")
                done.append(f"REPACK (CONCURRENTLY) {table}")
            for table in VACUUM_TABLES:
                await conn.execute(f"VACUUM (ANALYZE) {table}")
                done.append(f"VACUUM {table}")
        finally:
            await conn.close()
    return {"deleted_jobs": jobs.rowcount, "deleted_notifications": notes.rowcount, "ran": done}


HANDLERS: dict[str, Handler] = {
    "fx.sync": fx_sync,
    "alerts.expiry": expiry_alerts,
    "maintenance": maintenance,
}
