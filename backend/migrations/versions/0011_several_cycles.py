"""Several CPE cycles per certification, told apart by their start date (ADR-23).

Revision ID: 0011
Revises: 0010
"""

from __future__ import annotations

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE cpe_cycles DROP CONSTRAINT cpe_cycles_user_id_credential_key")
    op.execute("ALTER TABLE cpe_cycles ADD CONSTRAINT cpe_cycles_user_id_credential_start_date_key "
               "UNIQUE (user_id, credential, start_date)")


def downgrade() -> None:
    # Fails if someone has two cycles for one certification: which one to drop is not a migration's decision.
    op.execute("ALTER TABLE cpe_cycles DROP CONSTRAINT cpe_cycles_user_id_credential_start_date_key")
    op.execute("ALTER TABLE cpe_cycles ADD CONSTRAINT cpe_cycles_user_id_credential_key UNIQUE (user_id, credential)")
