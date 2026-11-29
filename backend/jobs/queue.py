"""PostgreSQL job queue (ADR-17): idempotent enqueue, SKIP LOCKED claim, leases, backoff, dead letters.

Every function takes an AsyncSession and runs inside the caller's transaction. The worker commits the
claim before running a handler, so no transaction is held across network I/O.
"""

import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

CHANNEL = "learntrack_jobs"
BACKOFF_BASE = timedelta(seconds=30)
BACKOFF_MAX = timedelta(hours=1)


@dataclass(frozen=True)
class Job:
    id: uuid.UUID
    kind: str
    payload: dict[str, Any]
    tenant_id: uuid.UUID | None
    user_id: uuid.UUID | None
    attempts: int
    max_attempts: int


def backoff(attempts: int) -> timedelta:
    """30 s, 1 min, 2 min, 4 min … capped at one hour."""
    return min(BACKOFF_BASE * (2 ** max(attempts - 1, 0)), BACKOFF_MAX)


async def enqueue(s: AsyncSession, kind: str, payload: dict[str, Any] | None = None, *,
                  dedupe_key: str | None = None, run_at: datetime | None = None,
                  tenant_id: uuid.UUID | None = None, user_id: uuid.UUID | None = None,
                  max_attempts: int = 5) -> tuple[dict[str, Any], bool]:
    """Queue a job, or return the existing one with the same dedupe_key. Returns (job, created).

    ON CONFLICT DO SELECT (PostgreSQL 19) returns the existing row without writing it again.
    """
    row = (await s.execute(text(
        """
        INSERT INTO background_jobs (kind, payload, dedupe_key, run_at, tenant_id, user_id, max_attempts)
        VALUES (:kind, CAST(:payload AS jsonb), :dedupe_key, COALESCE(:run_at, now()), :tenant_id, :user_id,
                :max_attempts)
        ON CONFLICT (dedupe_key) DO SELECT
        RETURNING *, (created_at = now()) AS created   -- DO SELECT rows were created by an earlier transaction
        """
    ), {"kind": kind, "payload": json.dumps(payload or {}), "dedupe_key": dedupe_key, "run_at": run_at,
        "tenant_id": tenant_id, "user_id": user_id, "max_attempts": max_attempts})).mappings().one()
    created = bool(row["created"])
    if created:
        # Delivered on commit; only a wake-up hint — the worker also polls.
        await s.execute(text("SELECT pg_notify(:ch, :kind)"), {"ch": CHANNEL, "kind": kind})
    return job_dict(row), created


async def claim(s: AsyncSession, worker_id: str, lease: timedelta) -> Job | None:
    """Take the oldest due job. Concurrent workers skip rows another worker has locked."""
    row = (await s.execute(text(
        """
        UPDATE background_jobs
           SET status = 'running', attempts = attempts + 1, locked_by = :worker,
               locked_until = now() + :lease, started_at = now(), last_error = NULL
         WHERE id = (
               SELECT id FROM background_jobs
                WHERE status IN ('queued', 'failed') AND run_at <= now()
                ORDER BY run_at, id
                FOR UPDATE SKIP LOCKED
                LIMIT 1)
        RETURNING id, kind, payload, tenant_id, user_id, attempts, max_attempts
        """
    ), {"worker": worker_id, "lease": lease})).mappings().one_or_none()
    return None if row is None else Job(**row)


async def complete(s: AsyncSession, job: Job, result: dict[str, Any] | None) -> None:
    await s.execute(text(
        """
        UPDATE background_jobs
           SET status = 'done', result = CAST(:result AS jsonb), finished_at = now(),
               locked_until = NULL, locked_by = NULL
         WHERE id = :id
        """
    ), {"id": job.id, "result": json.dumps(result or {}, default=str)})


async def fail(s: AsyncSession, job: Job, error: str, permanent: bool = False) -> str:
    """Retry later with backoff, or give up after max_attempts (or at once if `permanent`).
    Returns the new status."""
    status = "dead" if permanent or job.attempts >= job.max_attempts else "failed"
    await s.execute(text(
        """
        UPDATE background_jobs
           SET status = :status, last_error = :error, locked_until = NULL, locked_by = NULL,
               run_at = CASE WHEN :retry THEN now() + :delay ELSE run_at END,
               finished_at = CASE WHEN :retry THEN NULL ELSE now() END
         WHERE id = :id
        """
    ), {"id": job.id, "status": status, "retry": status == "failed", "error": error[:2000],
        "delay": backoff(job.attempts)})
    return status


async def reap_expired_leases(s: AsyncSession) -> int:
    """A worker that died mid-job leaves it 'running'; after the lease ends it is retried
    (or marked dead if it has used up its attempts)."""
    result = await s.execute(text(
        """
        UPDATE background_jobs
           SET status = CASE WHEN attempts >= max_attempts THEN 'dead' ELSE 'failed' END,
               last_error = 'Lease expired (worker stopped or job ran too long)',
               locked_until = NULL, locked_by = NULL,
               finished_at = CASE WHEN attempts >= max_attempts THEN now() ELSE NULL END
         WHERE status = 'running' AND locked_until < now()
        """
    ))
    return result.rowcount or 0


async def get_job(s: AsyncSession, job_id: uuid.UUID) -> dict[str, Any] | None:
    row = (await s.execute(text("SELECT * FROM background_jobs WHERE id = :id"), {"id": job_id})).mappings().first()
    return None if row is None else job_dict(row)


def job_dict(row: Any) -> dict[str, Any]:
    """The public view of a job (API and UI)."""
    return {
        "id": str(row["id"]),
        "kind": row["kind"],
        "status": row["status"],
        "attempts": row["attempts"],
        "max_attempts": row["max_attempts"],
        "run_at": row["run_at"].isoformat() if row["run_at"] else None,
        "created_at": row["created_at"].isoformat() if row["created_at"] else None,
        "finished_at": row["finished_at"].isoformat() if row["finished_at"] else None,
        "last_error": row["last_error"],
        "result": row["result"],
    }
