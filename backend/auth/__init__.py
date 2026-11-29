"""Phase 3 sign-in: OIDC + PKCE handled by the API, encrypted server-side sessions (ADR-16)."""

SESSION_COOKIE = "lt_session"
LOGIN_COOKIE = "lt_login"
SESSION_HEADER = "X-Session-Id"
