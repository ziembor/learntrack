"""An invited person accepts or declines (ADR-28).

Revision ID: 0014
Revises: 0013
"""

from __future__ import annotations

from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE tenant_invites ADD COLUMN declined_at TIMESTAMPTZ")


def downgrade() -> None:
    # Without the column a declined invite would join the person at their first sign-in.
    op.execute("DELETE FROM tenant_invites WHERE declined_at IS NOT NULL")
    op.execute("ALTER TABLE tenant_invites DROP COLUMN declined_at")
