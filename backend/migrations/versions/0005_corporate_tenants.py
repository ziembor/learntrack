"""Corporate tenants and roles (ADR-18): user roles, cost centers, domain mappings, invites, audit log.

`audit_events` is append-only: a trigger rejects UPDATE and DELETE. It has no foreign keys so the
trail outlives the tenants and users it mentions.

Revision ID: 0005
Revises: 0004
"""

from __future__ import annotations

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE cost_centers (
            id             UUID PRIMARY KEY DEFAULT uuidv7(),
            tenant_id      UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            code           VARCHAR(32) NOT NULL,
            name           TEXT NOT NULL,
            annual_budget  NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (annual_budget >= 0),
            currency       CHAR(3) NOT NULL,
            UNIQUE (tenant_id, code)
        )
        """
    )
    op.execute(
        """
        ALTER TABLE users
            ADD COLUMN role VARCHAR(16) NOT NULL DEFAULT 'learner'
                CHECK (role IN ('learner', 'manager', 'tenant_admin')),
            ADD COLUMN is_platform_admin BOOLEAN NOT NULL DEFAULT false,
            ADD COLUMN email_verified BOOLEAN NOT NULL DEFAULT false,
            ADD COLUMN cost_center_id UUID REFERENCES cost_centers(id) ON DELETE SET NULL
        """
    )
    op.execute(
        """
        CREATE TABLE tenant_domains (
            id         UUID PRIMARY KEY DEFAULT uuidv7(),
            tenant_id  UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            domain     TEXT NOT NULL CHECK (domain = lower(domain) AND domain ~ '^[a-z0-9.-]+\\.[a-z]{2,}$'),
            issuer     TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (domain, issuer)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE tenant_invites (
            id         UUID PRIMARY KEY DEFAULT uuidv7(),
            tenant_id  UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            email      TEXT NOT NULL CHECK (email = lower(email)),
            role       VARCHAR(16) NOT NULL CHECK (role IN ('learner', 'manager', 'tenant_admin')),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            used_at    TIMESTAMPTZ,
            UNIQUE (tenant_id, email)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE audit_events (
            id             UUID PRIMARY KEY DEFAULT uuidv7(),
            tenant_id      UUID,
            actor_user_id  UUID,
            actor_label    TEXT NOT NULL DEFAULT '',
            action         VARCHAR(64) NOT NULL,
            target_type    VARCHAR(32) NOT NULL DEFAULT '',
            target_id      TEXT,
            before_state   JSONB,
            after_state    JSONB,
            created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX audit_events_tenant_idx ON audit_events (tenant_id, created_at DESC)")
    op.execute(
        """
        CREATE FUNCTION audit_events_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'audit_events is append-only (% refused)', TG_OP USING ERRCODE = 'insufficient_privilege';
        END $$
        """
    )
    op.execute(
        "CREATE TRIGGER audit_events_no_change BEFORE UPDATE OR DELETE ON audit_events "
        "FOR EACH ROW EXECUTE FUNCTION audit_events_append_only()"
    )
    op.execute(
        "CREATE TRIGGER audit_events_no_truncate BEFORE TRUNCATE ON audit_events "
        "FOR EACH STATEMENT EXECUTE FUNCTION audit_events_append_only()"
    )


def downgrade() -> None:
    op.execute("DROP TABLE audit_events")
    op.execute("DROP FUNCTION audit_events_append_only()")
    op.execute("DROP TABLE tenant_invites")
    op.execute("DROP TABLE tenant_domains")
    op.execute("ALTER TABLE users DROP COLUMN cost_center_id, DROP COLUMN email_verified, DROP COLUMN is_platform_admin, "
               "DROP COLUMN role")
    op.execute("DROP TABLE cost_centers")
