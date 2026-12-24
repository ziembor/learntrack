"""One expiry alert per threshold and expiry date, so a renewed credential alerts again (ADR-22).

Revision ID: 0009
Revises: 0008
"""

from __future__ import annotations

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE notifications DROP CONSTRAINT notifications_once")
    op.execute("ALTER TABLE notifications ADD CONSTRAINT notifications_once "
               "UNIQUE NULLS NOT DISTINCT (user_id, kind, ref_id, threshold, due_date)")


def downgrade() -> None:
    # The old key allows one alert per threshold: keep the one with the latest due date.
    op.execute("""
        DELETE FROM notifications n USING notifications newer
        WHERE newer.user_id = n.user_id AND newer.kind = n.kind AND newer.threshold = n.threshold
          AND newer.ref_id IS NOT DISTINCT FROM n.ref_id
          AND (COALESCE(newer.due_date, '-infinity'), newer.id) > (COALESCE(n.due_date, '-infinity'), n.id)
    """)
    op.execute("ALTER TABLE notifications DROP CONSTRAINT notifications_once")
    op.execute("ALTER TABLE notifications ADD CONSTRAINT notifications_once "
               "UNIQUE NULLS NOT DISTINCT (user_id, kind, ref_id, threshold)")
