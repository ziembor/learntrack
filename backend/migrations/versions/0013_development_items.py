"""Personal development items: skills and practices in four perspectives (ADR-26).

Revision ID: 0013
Revises: 0012
"""

from __future__ import annotations

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE development_items (
            id UUID PRIMARY KEY DEFAULT uuidv7(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            kind VARCHAR(16) NOT NULL,
            title TEXT NOT NULL,
            knowledge_area VARCHAR(32),
            perspective VARCHAR(16) NOT NULL,
            current_level SMALLINT,
            target_level SMALLINT,
            frequency TEXT NOT NULL DEFAULT '',
            practice_state VARCHAR(16),
            note TEXT NOT NULL DEFAULT '',
            shared BOOLEAN NOT NULL DEFAULT false,
            starter_code VARCHAR(64),
            reviewed_on DATE NOT NULL,
            achieved_on DATE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT development_items_starter_key UNIQUE (user_id, starter_code),
            CONSTRAINT development_items_perspective_chk
                CHECK (perspective IN ('yesterday', 'today', 'year', 'future')),
            CONSTRAINT development_items_kind_chk CHECK (
                (kind = 'skill' AND target_level IS NOT NULL AND target_level BETWEEN 1 AND 4
                    AND (current_level IS NULL OR current_level BETWEEN 0 AND 4) AND practice_state IS NULL)
                OR (kind = 'practice' AND target_level IS NULL AND current_level IS NULL
                    AND practice_state IS NOT NULL
                    AND practice_state IN ('not-started', 'sometimes', 'regularly')))
        )
    """)
    op.execute("CREATE INDEX ix_development_items_tenant ON development_items (tenant_id, id)")
    op.execute("""
        CREATE TABLE development_item_activities (
            item_id UUID NOT NULL REFERENCES development_items(id) ON DELETE CASCADE,
            activity_id UUID NOT NULL REFERENCES learning_activities(id) ON DELETE CASCADE,
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            rated BOOLEAN NOT NULL DEFAULT false,
            PRIMARY KEY (item_id, activity_id)
        )
    """)
    op.execute("CREATE INDEX development_item_activities_activity_idx ON development_item_activities (activity_id)")


def downgrade() -> None:
    op.execute("DROP TABLE development_item_activities")
    op.execute("DROP TABLE development_items")
