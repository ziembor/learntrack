"""When an exam was passed, so that a CPE claim for the first pass is not refused as a retake.

Revision ID: 0008
Revises: 0007
"""

from __future__ import annotations

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # NULL for exams recorded before this change; importing the transcript again fills the date in.
    op.execute("ALTER TABLE passed_exams ADD COLUMN passed_on DATE")


def downgrade() -> None:
    op.execute("ALTER TABLE passed_exams DROP COLUMN passed_on")
