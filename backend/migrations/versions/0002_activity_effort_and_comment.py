"""Real effort and a comment on learning activities.

`duration_minutes` is the expected effort; `actual_minutes` is what the learner really spent (NULL = not logged).
`comment` is a free-text note.

Revision ID: 0002
Revises: 0001
"""

from __future__ import annotations

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE learning_activities "
        "ADD COLUMN actual_minutes INTEGER CHECK (actual_minutes >= 0), "
        "ADD COLUMN comment TEXT CHECK (char_length(comment) <= 4000)"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE learning_activities DROP COLUMN comment, DROP COLUMN actual_minutes")
