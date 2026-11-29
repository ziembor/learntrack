"""OIDC sign-in (ADR-16): user identity columns, pending logins and encrypted sessions.

Both auth tables are UNLOGGED: they are lost on a crash, which only signs everybody out.
`auth_sessions` stores sha256(session id), never the id itself, and the IdP tokens as AES-256-GCM ciphertext.

Revision ID: 0003
Revises: 0002
"""

from __future__ import annotations

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE users
            ADD COLUMN oidc_issuer  TEXT,
            ADD COLUMN oidc_subject TEXT,
            ADD COLUMN email        TEXT,
            ADD CONSTRAINT users_oidc_identity_key UNIQUE (oidc_issuer, oidc_subject),
            ADD CONSTRAINT users_oidc_pair_chk CHECK ((oidc_issuer IS NULL) = (oidc_subject IS NULL))
        """
    )
    op.execute(
        """
        CREATE UNLOGGED TABLE auth_pending_logins (
            state_hash    BYTEA PRIMARY KEY CHECK (octet_length(state_hash) = 32),
            nonce         TEXT NOT NULL,
            code_verifier TEXT NOT NULL,
            return_to     TEXT NOT NULL,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE UNLOGGED TABLE auth_sessions (
            id           UUID PRIMARY KEY DEFAULT uuidv7(),
            sid_hash     BYTEA NOT NULL UNIQUE CHECK (octet_length(sid_hash) = 32),
            user_id      UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            tenant_id    UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            tokens       BYTEA NOT NULL,
            created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            expires_at   TIMESTAMPTZ NOT NULL
        )
        """
    )
    op.execute("CREATE INDEX auth_sessions_user_idx ON auth_sessions (user_id)")
    op.execute("CREATE INDEX auth_sessions_expires_idx ON auth_sessions (expires_at)")


def downgrade() -> None:
    op.execute("DROP TABLE auth_sessions")
    op.execute("DROP TABLE auth_pending_logins")
    op.execute(
        "ALTER TABLE users DROP CONSTRAINT users_oidc_pair_chk, DROP CONSTRAINT users_oidc_identity_key, "
        "DROP COLUMN email, DROP COLUMN oidc_subject, DROP COLUMN oidc_issuer"
    )
