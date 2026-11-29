"""Initial schema: tenants, users, roadmap, credentials, CPE, evidence vault, FX rates.

Requires PostgreSQL 18+ (native uuidv7(), VIRTUAL generated columns). Row-level
security is intentionally not enabled yet; it lands with OIDC in phase 3.

Revision ID: 0001
Revises:
Create Date: 2026-11-29
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

UPGRADE = [
    """
    CREATE TABLE tenants (
        id             UUID PRIMARY KEY DEFAULT uuidv7(),
        slug           VARCHAR(64) NOT NULL UNIQUE,
        name           TEXT NOT NULL,
        kind           VARCHAR(16) NOT NULL DEFAULT 'personal' CHECK (kind IN ('personal', 'corporate')),
        base_currency  CHAR(3) NOT NULL DEFAULT 'PLN' CHECK (base_currency IN ('PLN', 'EUR', 'USD')),
        created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE users (
        id            UUID PRIMARY KEY DEFAULT uuidv7(),
        tenant_id     UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        dev_login     VARCHAR(64) UNIQUE,
        display_name  TEXT NOT NULL DEFAULT '',
        headline      TEXT NOT NULL DEFAULT '',
        bodies        VARCHAR(16)[] NOT NULL DEFAULT '{}',
        onboarded     BOOLEAN NOT NULL DEFAULT false,
        created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX ix_users_tenant ON users (tenant_id, id)",
    """
    CREATE TABLE learning_activities (
        id                UUID PRIMARY KEY DEFAULT uuidv7(),
        tenant_id         UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        user_id           UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        code              VARCHAR(64) NOT NULL,
        title             TEXT NOT NULL,
        activity_type     VARCHAR(32) NOT NULL CHECK (activity_type IN (
                              'exam', 'refresh', 'course', 'esi-course', 'blended-course', 'workshop',
                              'webinar', 'conference', 'book', 'assessment')),
        delivery_method   VARCHAR(64),
        level             VARCHAR(32),
        knowledge_area    VARCHAR(32),
        status            VARCHAR(32) NOT NULL DEFAULT 'planned' CHECK (status IN (
                              'planned', 'prepare', 'paid', 'it-happens-now', 'done', 'postponed',
                              'failed-rework', 'failed-abandon', 'abandon')),
        priority          SMALLINT NOT NULL DEFAULT 2 CHECK (priority BETWEEN 0 AND 5),
        duration_minutes  INTEGER CHECK (duration_minutes >= 0),
        baseline_cpe      NUMERIC(5,2) GENERATED ALWAYS AS (
                              ROUND((COALESCE(duration_minutes, 0) / 60.0) * 4, 0) / 4.0
                          ) VIRTUAL,
        cost_amount       NUMERIC(12,2) CHECK (cost_amount >= 0),
        cost_currency     CHAR(3) CHECK (cost_currency IN ('PLN', 'EUR', 'USD')),
        funding_source    TEXT,
        pathway           TEXT,
        start_date        DATE,
        end_date          DATE,
        exam_date         DATE,
        replaces_id       UUID REFERENCES learning_activities(id),
        created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX ix_activities_tenant ON learning_activities (tenant_id, id)",
    """
    CREATE TABLE credentials (
        id                 UUID PRIMARY KEY DEFAULT uuidv7(),
        tenant_id          UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        user_id            UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        cert_id            VARCHAR(64) NOT NULL,
        name               TEXT NOT NULL,
        issuer             VARCHAR(64) NOT NULL,
        kind               VARCHAR(32) NOT NULL,
        credential_number  VARCHAR(128) NOT NULL DEFAULT '',
        earned             DATE,
        expires            DATE,
        source             VARCHAR(32) NOT NULL DEFAULT 'manual',
        badge_url          TEXT NOT NULL DEFAULT '',
        UNIQUE (user_id, cert_id)
    )
    """,
    "CREATE INDEX ix_credentials_tenant ON credentials (tenant_id, id)",
    """
    CREATE TABLE passed_exams (
        id         UUID PRIMARY KEY DEFAULT uuidv7(),
        tenant_id  UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        user_id    UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        exam_code  VARCHAR(64) NOT NULL,
        UNIQUE (user_id, exam_code)
    )
    """,
    "CREATE INDEX ix_passed_exams_tenant ON passed_exams (tenant_id, id)",
    """
    CREATE TABLE cpe_cycles (
        id            UUID PRIMARY KEY DEFAULT uuidv7(),
        tenant_id     UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        user_id       UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        credential    VARCHAR(64) NOT NULL,
        body          VARCHAR(16) NOT NULL DEFAULT 'ISC2',
        membership    VARCHAR(16) NOT NULL CHECK (membership IN ('member', 'associate')),
        start_date    DATE NOT NULL,
        end_date      DATE NOT NULL CHECK (end_date > start_date),
        amf_amount    NUMERIC(10,2) NOT NULL DEFAULT 0,
        amf_currency  CHAR(3) NOT NULL DEFAULT 'USD',
        amf_due       DATE,
        amf_paid      BOOLEAN NOT NULL DEFAULT false,
        UNIQUE (user_id, credential)
    )
    """,
    "CREATE INDEX ix_cpe_cycles_tenant ON cpe_cycles (tenant_id, id)",
    """
    CREATE TABLE cpe_entries (
        id             UUID PRIMARY KEY DEFAULT uuidv7(),
        tenant_id      UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        user_id        UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        credential     VARCHAR(64) NOT NULL,
        title          TEXT NOT NULL,
        category       VARCHAR(32) NOT NULL,
        cpe_group      CHAR(1) NOT NULL CHECK (cpe_group IN ('A', 'B')),
        credits        NUMERIC(5,2) NOT NULL CHECK (credits > 0 AND credits <= 40),
        activity_date  DATE NOT NULL,
        exam_code      VARCHAR(64),
        summary        TEXT NOT NULL DEFAULT '',
        activity_id    UUID REFERENCES learning_activities(id) ON DELETE SET NULL,
        created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX ix_cpe_entries_tenant ON cpe_entries (tenant_id, id)",
    """
    CREATE TABLE evidence_blobs (
        id           UUID PRIMARY KEY DEFAULT uuidv7(),
        tenant_id    UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        sha256_hash  CHAR(64) NOT NULL,
        payload      BYTEA NOT NULL,
        UNIQUE (tenant_id, sha256_hash)
    )
    """,
    "ALTER TABLE evidence_blobs ALTER COLUMN payload SET COMPRESSION lz4",
    """
    CREATE TABLE evidence_files (
        id           UUID PRIMARY KEY DEFAULT uuidv7(),
        tenant_id    UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        entry_id     UUID NOT NULL REFERENCES cpe_entries(id) ON DELETE CASCADE,
        blob_id      UUID REFERENCES evidence_blobs(id),
        filename     TEXT NOT NULL,
        mime         VARCHAR(128) NOT NULL,
        size_bytes   BIGINT NOT NULL CHECK (size_bytes >= 0),
        sha256_hash  VARCHAR(64) NOT NULL,
        uploaded_at  DATE NOT NULL DEFAULT CURRENT_DATE
    )
    """,
    "CREATE INDEX ix_evidence_files_tenant ON evidence_files (tenant_id, id)",
    "CREATE INDEX ix_evidence_files_entry ON evidence_files (entry_id)",
    """
    CREATE TABLE fx_rates (
        as_of     DATE NOT NULL,
        currency  CHAR(3) NOT NULL,
        per_eur   NUMERIC(14,6) NOT NULL CHECK (per_eur > 0),
        source    TEXT NOT NULL,
        PRIMARY KEY (as_of, currency)
    )
    """,
]

TABLES = [
    "fx_rates", "evidence_files", "evidence_blobs", "cpe_entries", "cpe_cycles", "passed_exams",
    "credentials", "learning_activities", "users", "tenants",
]


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
