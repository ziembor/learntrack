"""Learning providers (ADR-20): platform, tenant and user lists in one table, and a link from activities.

Platform rows have no tenant and no user, tenant rows have a tenant, user rows have both. Uniqueness uses
NULLS NOT DISTINCT so that it also holds within the platform list and within each tenant list.
The activity foreign key is NO ACTION (checked at the end of the statement), not RESTRICT: deleting a provider
that is in use fails, while deleting a user or tenant can still remove activities and providers together.

Revision ID: 0006
Revises: 0005
"""

from __future__ import annotations

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

# Frozen copy of backend.domain.providers.PLATFORM_PROVIDERS as of this revision. Never edit it afterwards.
PLATFORM_PROVIDERS = (
    ("mslearn", "Microsoft Learn", "https://learn.microsoft.com"),
    ("isc2", "ISC2", "https://www.isc2.org"),
    ("isaca", "ISACA", "https://www.isaca.org"),
    ("pmi", "PMI", "https://www.pmi.org"),
    ("comptia", "CompTIA", "https://www.comptia.org"),
    ("coursera", "Coursera", "https://www.coursera.org"),
    ("udemy", "Udemy", "https://www.udemy.com"),
    ("pluralsight", "Pluralsight", "https://www.pluralsight.com"),
)


def upgrade() -> None:
    op.execute(
        r"""
        CREATE TABLE learning_providers (
            id         UUID PRIMARY KEY DEFAULT uuidv7(),
            scope      VARCHAR(16) NOT NULL CHECK (scope IN ('platform', 'tenant', 'user')),
            tenant_id  UUID REFERENCES tenants(id) ON DELETE CASCADE,
            user_id    UUID REFERENCES users(id) ON DELETE CASCADE,
            code       VARCHAR(64) NOT NULL CHECK (code ~ '^[a-z0-9][a-z0-9-]*$'),
            name       TEXT NOT NULL CHECK (name = btrim(name) AND char_length(name) BETWEEN 1 AND 200),
            url        TEXT NOT NULL CHECK (url ~* '^https?://[^/\s]\S*$' AND char_length(url) <= 2000),
            archived   BOOLEAN NOT NULL DEFAULT false,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT learning_providers_scope_owner_chk CHECK (
                (scope = 'platform' AND tenant_id IS NULL AND user_id IS NULL)
                OR (scope = 'tenant' AND tenant_id IS NOT NULL AND user_id IS NULL)
                OR (scope = 'user' AND tenant_id IS NOT NULL AND user_id IS NOT NULL)
            )
        )
        """
    )
    # The owner pair identifies one list, because the CHECK above ties it to the scope.
    op.execute(
        "CREATE UNIQUE INDEX learning_providers_code_key "
        "ON learning_providers (tenant_id, user_id, code) NULLS NOT DISTINCT"
    )
    op.execute(
        "CREATE UNIQUE INDEX learning_providers_name_key "
        "ON learning_providers (tenant_id, user_id, lower(name)) NULLS NOT DISTINCT"
    )
    op.execute("CREATE INDEX learning_providers_user_idx ON learning_providers (user_id)")

    op.execute("ALTER TABLE learning_activities ADD COLUMN provider_id UUID REFERENCES learning_providers(id)")
    op.execute("CREATE INDEX learning_activities_provider_idx ON learning_activities (provider_id)")

    rows = ", ".join(f"('platform', '{code}', '{name}', '{url}')" for code, name, url in PLATFORM_PROVIDERS)
    op.execute(f"INSERT INTO learning_providers (scope, code, name, url) VALUES {rows}")


def downgrade() -> None:
    op.execute("ALTER TABLE learning_activities DROP COLUMN provider_id")
    op.execute("DROP TABLE learning_providers")
