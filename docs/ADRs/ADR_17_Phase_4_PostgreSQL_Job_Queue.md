# ADR-17: Phase 4 background work: a PostgreSQL job queue, a worker and a scheduler

| Field | Value |
|---|---|
| Status | Accepted (slice A: queue, worker, scheduler, FX sync, expiry alerts, maintenance). Slice B: the MS Learn import reads a pasted transcript (see Follow-ups); PDF catalog parsing is waiting for a real sample. The alert uniqueness rule is **superseded by [ADR-22](ADR_22_Expiry_Alerts_Per_Expiry_Date.md)**. |
| Date | 2026-11-29 |
| Deciders | Project owner ("Go to next phase", after skipping RLS), main working session |
| Related | ADR-06 (PostgreSQL only), ADR-13 (phase order, verify PG19 claims), ADR-16 (sign-in), req NFR-1, FR-3, compose `worker-sync` and `scheduler` |

## Context
ADR-13 puts background work in phase 4: a PostgreSQL queue (`FOR UPDATE SKIP LOCKED` with LISTEN/NOTIFY), real MS Learn sync, PDF catalog parsing, and a scheduler for FX and expiry alerts. NFR-1 also asks for `ON CONFLICT DO SELECT` and weekly `REPACK (CONCURRENTLY)`. The project owner chose to skip row-level security (phase 3 slice B) for now.

## PG19 verification (ADR-13 follow-up), on `postgres:19.0-alpine`
| Claim | Result |
|---|---|
| `INSERT … ON CONFLICT DO SELECT … RETURNING` | **Works.** It returns the existing row without writing. Used for enqueueing. |
| `REPACK (CONCURRENTLY)` | **Works**, with three limits: the table needs an identity index (a primary key); it **cannot run inside a transaction block**; and it is **refused for UNLOGGED tables** ("only supported for permanent relations"). So `auth_sessions` and `auth_pending_logins` get a plain `VACUUM`, not REPACK. |
| "Multi-channel LISTEN/NOTIFY" | Only standard `LISTEN`/`NOTIFY`/`pg_notify` is visible; settings are `max_notify_queue_pages` and `notify_buffers`. We rely only on the standard behaviour. |

## Decision
1. **The `background_jobs` table is permanent (logged).** Its columns:
   - `kind`, `payload jsonb`;
   - nullable `tenant_id` and `user_id` (FX sync is global), so RLS can later set the tenant per job;
   - `status` (`queued` → `running` → `done` | `failed` → `dead`), `attempts`, `max_attempts`, `run_at`;
   - lease `locked_until`/`locked_by`, `last_error`, `result jsonb`, timestamps;
   - `dedupe_key`.
2. **Idempotent enqueue.** `dedupe_key` is **unique across all statuses**, and enqueue uses `ON CONFLICT (dedupe_key) DO SELECT`.
   - Scheduled keys name their period: `fx.sync:2026-11-29`, `alerts.expiry:2026-11-29`, `maintenance:2026-W48`.
   - So a restarted scheduler, or two of them, cannot queue a period twice, even after the first run has finished. A partial unique index on open jobs only would allow that.
   - Manual "refresh now" jobs use a per-minute key, which also absorbs double clicks.
3. **Claim, then run, in separate transactions.**
   - A short committed transaction claims one due job: `UPDATE … WHERE id = (SELECT … FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING`. It sets `running`, the lease and `attempts + 1`.
   - The handler runs in its own transaction. No transaction is held open across network I/O.
4. **Recovery.**
   - A reaper puts `running` jobs whose lease has expired back to `queued`.
   - Failures retry with exponential backoff through `run_at`. After `max_attempts` a job is `dead` and keeps its last error.
   - Delivery is at-least-once, so every handler is idempotent (upserts, `ON CONFLICT DO NOTHING`).
5. **NOTIFY is only a wakeup hint.**
   - `pg_notify('learntrack_jobs', kind)` runs in the enqueue transaction and fires on commit.
   - The worker LISTENs on its own raw asyncpg connection. A pooled connection (SQLAlchemy, or pgbouncer in transaction mode) cannot hold a LISTEN.
   - The worker also polls every 30 s, because notifications sent while it is down are lost.
6. **Scheduler.** It is a small loop (`python -m backend.scheduler`) that enqueues each due period by dedupe key, not APScheduler as the requirements name it. The database key gives correctness, so APScheduler would add a dependency and nothing more.
   - **Daily:** FX after 16:30 Europe/Berlin (ECB publishes around 16:00 CET), and expiry alerts at 06:00.
   - **Weekly:** maintenance on Sunday at 03:00.
7. **Jobs in slice A:**
   - **`fx.sync`:** fetches the ECB daily reference XML (`eurofxref-daily.xml`, rates per EUR, which matches `fx_rates.per_eur`, and includes PLN and USD). It upserts on `(as_of, currency)`, with `as_of` taken from the feed (no rates on weekends or holidays), not today. NBP is not needed for PLN/EUR/USD.
   - **`alerts.expiry`:** for every credential that expires within 90, 60 or 30 days, it creates one notification for the smallest threshold reached. The `notifications` table has a unique `(user_id, kind, ref_id, threshold)`, so each alert fires once.
   - **`maintenance`:**
     - deletes finished jobs older than 30 days and read notifications older than 180 days;
     - `REPACK (CONCURRENTLY)` on `background_jobs` and `notifications`, in autocommit;
     - `VACUUM` on the two UNLOGGED auth tables.
8. **Processes.** `python -m backend.worker` and `python -m backend.scheduler` match the `worker-sync` and `scheduler` containers in the requirements. Both run on the host for now, like the API.

## Consequences
- Positive: no Redis or Celery. Jobs are visible and debuggable with SQL. Restarts and duplicate schedulers are safe.
- Positive: the UI gets a persistent "new since you last looked" list (notifications) and a "refresh rates now" action with visible job status.
- Negative:
  - polling adds up to 30 s latency if a NOTIFY is missed;
  - one worker processes one job at a time (scale out by running more workers; SKIP LOCKED makes that safe);
  - the alert job scans all tenants, and will need a per-tenant loop once RLS is on.
- Requirement gaps recorded here:
  - REPACK does not apply to the UNLOGGED session tables;
  - "multi-channel" NOTIFY is treated as plain NOTIFY.

## Follow-ups (slice B)
- **MS Learn import (changed 2026-12-05, no job needed):** the learner pastes the text of their transcript page into the Credentials page or the first-run wizard.
  - Planned first as a share-link fetch, then as a PDF upload. Dropped: printing the transcript page gave a PDF with no text layer (letters drawn as shapes), and OCR or an external AI service was not wanted.
  - Only the "Active certifications" and "Passed exams" tables are read (`backend/domain/mslearn_transcript.py`). Applied skills, learning paths and modules are not imported.
  - A certification shows the exams passed on the day it was earned; the transcript does not link them.
  - Import never empties a field or moves an expiry date earlier. The pasted text is not stored.
- **PDF catalog parsing:** needs a real sample catalog. The requirements do not describe the layout, so no parser will be built against an invented one.
