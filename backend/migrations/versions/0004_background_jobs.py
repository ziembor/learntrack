"""Background jobs queue and learner notifications (ADR-17).

`background_jobs`: claimed with FOR UPDATE SKIP LOCKED; `dedupe_key` is unique across all statuses so a
scheduled period (e.g. fx.sync:2026-11-29) can be queued only once, enqueued with ON CONFLICT DO SELECT.
`notifications`: one row per (user, kind, ref, threshold), so each expiry alert fires once.

Revision ID: 0004
Revises: 0003
"""

from __future__ import annotations

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE background_jobs (
            id            UUID PRIMARY KEY DEFAULT uuidv7(),
            kind          VARCHAR(64) NOT NULL,
            payload       JSONB NOT NULL DEFAULT '{}'::jsonb,
            tenant_id     UUID REFERENCES tenants(id) ON DELETE CASCADE,
            user_id       UUID REFERENCES users(id) ON DELETE CASCADE,
            status        VARCHAR(16) NOT NULL DEFAULT 'queued'
                          CHECK (status IN ('queued', 'running', 'done', 'failed', 'dead')),
            attempts      SMALLINT NOT NULL DEFAULT 0,
            max_attempts  SMALLINT NOT NULL DEFAULT 5 CHECK (max_attempts > 0),
            run_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
            locked_until  TIMESTAMPTZ,
            locked_by     TEXT,
            last_error    TEXT,
            result        JSONB,
            dedupe_key    TEXT UNIQUE,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
            started_at    TIMESTAMPTZ,
            finished_at   TIMESTAMPTZ
        )
        """
    )
    # The claim query scans only due, open jobs.
    op.execute("CREATE INDEX background_jobs_due_idx ON background_jobs (run_at) WHERE status IN ('queued', 'failed')")
    op.execute("CREATE INDEX background_jobs_lease_idx ON background_jobs (locked_until) WHERE status = 'running'")
    op.execute("CREATE INDEX background_jobs_user_idx ON background_jobs (user_id, created_at DESC)")
    op.execute(
        """
        CREATE TABLE notifications (
            id          UUID PRIMARY KEY DEFAULT uuidv7(),
            tenant_id   UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            kind        VARCHAR(32) NOT NULL,
            ref_id      UUID,
            threshold   SMALLINT NOT NULL DEFAULT 0,
            title       TEXT NOT NULL,
            body        TEXT NOT NULL DEFAULT '',
            due_date    DATE,
            created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
            read_at     TIMESTAMPTZ,
            CONSTRAINT notifications_once UNIQUE NULLS NOT DISTINCT (user_id, kind, ref_id, threshold)
        )
        """
    )
    op.execute("CREATE INDEX notifications_user_idx ON notifications (user_id, created_at DESC)")


def downgrade() -> None:
    op.execute("DROP TABLE notifications")
    op.execute("DROP TABLE background_jobs")
