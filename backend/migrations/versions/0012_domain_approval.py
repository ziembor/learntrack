"""An email domain joins people to an organisation only after a Platform Admin approves it (ADR-24).

Revision ID: 0012
Revises: 0011
"""

from __future__ import annotations

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE tenant_domains ADD COLUMN approved_at TIMESTAMPTZ")
    # Domains claimed before this change keep working.
    op.execute("UPDATE tenant_domains SET approved_at = now()")
    op.execute("ALTER TABLE tenant_domains DROP CONSTRAINT tenant_domains_domain_issuer_key")
    op.execute("ALTER TABLE tenant_domains ADD CONSTRAINT tenant_domains_tenant_id_domain_issuer_key "
               "UNIQUE (tenant_id, domain, issuer)")
    op.execute("CREATE UNIQUE INDEX tenant_domains_approved_idx ON tenant_domains (domain, issuer) "
               "WHERE approved_at IS NOT NULL")


def downgrade() -> None:
    # Without the column every row joins people, so a claim that was never approved must not survive.
    op.execute("DELETE FROM tenant_domains WHERE approved_at IS NULL")
    op.execute("DROP INDEX tenant_domains_approved_idx")
    op.execute("ALTER TABLE tenant_domains DROP CONSTRAINT tenant_domains_tenant_id_domain_issuer_key")
    op.execute("ALTER TABLE tenant_domains ADD CONSTRAINT tenant_domains_domain_issuer_key UNIQUE (domain, issuer)")
    op.execute("ALTER TABLE tenant_domains DROP COLUMN approved_at")
