"""The 40-credit limit per activity is an ISC2 rule, checked in cpe_rules; ISACA and PMI have none.

Revision ID: 0010
Revises: 0009
"""

from __future__ import annotations

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE cpe_entries DROP CONSTRAINT cpe_entries_credits_check")
    op.execute("ALTER TABLE cpe_entries ADD CONSTRAINT cpe_entries_credits_check CHECK (credits > 0)")


def downgrade() -> None:
    # Fails if a claim above 40 exists: changing a learner's claim is not a migration's decision.
    op.execute("ALTER TABLE cpe_entries DROP CONSTRAINT cpe_entries_credits_check")
    op.execute("ALTER TABLE cpe_entries ADD CONSTRAINT cpe_entries_credits_check "
               "CHECK (credits > 0 AND credits <= 40)")
