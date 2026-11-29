# ADR-16: Phase 3 sign-in: OIDC with PKCE in the API, encrypted server-side sessions

| Field | Value |
|---|---|
| Status | Accepted (slice A: OIDC and sessions). Row-level security is slice B and still open. |
| Date | 2026-11-29 |
| Deciders | Project owner ("Start phase 3 (OIDC)"), main working session |
| Related | ADR-11 (mock login), ADR-13 (phase order), ADR-15 (insertion point `current_store()`), req NFR-3 |

## Context
Until now, the API trusted an `X-Dev-User` header (ADR-15). The requirements ask for these, with these env vars: `OIDC_ISSUER_URL`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET`, `SESSION_ENCRYPTION_KEY`:
- OAuth 2.1 Authorization Code with PKCE, with the callback handled by the backend and no DB credentials in the UI;
- access and refresh tokens encrypted with AES-256-GCM in an UNLOGGED `auth_sessions` table;
- an HttpOnly, Secure, SameSite=Lax session-ID cookie.

## Decision
1. **The API runs the whole flow.**
   - `GET /auth/login` creates `state`, `nonce` and a PKCE S256 verifier, stores them in the UNLOGGED table `auth_pending_logins` (10-minute lifetime), and redirects to the IdP.
   - `GET /auth/callback` does the following:
     - matches `state` against both the stored row and a short-lived `lt_login` cookie, which defeats login CSRF;
     - exchanges the code with the verifier;
     - validates the ID token's signature (JWKS), `iss`, `aud`, `exp` and `nonce` with **joserfc**;
     - creates the session.
   - `GET /auth/logout` deletes the session row and the cookie.
2. **Provider by discovery.** The provider is set by `OIDC_ISSUER_URL`, `OIDC_CLIENT_ID` and optionally `OIDC_CLIENT_SECRET`. Entra ID, Google and Okta then differ only in configuration. **GitHub is not an OIDC provider** for user sign-in (it issues no ID token), so it is deferred and would need its own OAuth adapter.
3. **Sessions.**
   - The browser holds only the random session ID, in the `lt_session` cookie: HttpOnly, SameSite=Lax, Secure unless `LEARNTRACK_COOKIE_SECURE=false` for local HTTP.
   - The database stores only `sha256(session id)`, so a leaked table cannot be replayed.
   - IdP tokens are stored as AES-256-GCM ciphertext with a fresh 96-bit nonce. The session-ID hash is the associated data, so a ciphertext cannot be moved to another row.
   - Sessions have an idle limit (default 2 h) and an absolute limit (default 12 h).
   - Tokens are kept for later phases (MS Learn sync, refresh). LearnTrack itself does not call IdP APIs yet.
4. **How the UI uses it.**
   - Streamlit only links to `/auth/login` (a same-tab link) and reads the session ID from `st.context.cookies`. This was proven on Streamlit 1.67: an HttpOnly cookie set by the API on another port of the same host is visible there.
   - The UI then calls the API server-to-server with an `X-Session-Id` header.
   - `/api/v1` accepts the session **only from that header, never from the cookie**. A browser therefore cannot be tricked into making cookie-authenticated writes, so no CSRF tokens are needed. The cookie is used only on `/auth/*`.
5. **Identity.**
   - Users are keyed on (`oidc_issuer`, `oidc_subject`); email is only an attribute.
   - On first sign-in the API creates a personal tenant and a user with `onboarded=false`, so the existing first-run wizard runs.
   - Mapping email domains to corporate tenants belongs to phase 5.
6. **Dev sign-in stays, but off by default when OIDC is configured.**
   - `LEARNTRACK_DEV_LOGIN` defaults to "on when no issuer is set".
   - Tests set it explicitly, and a test proves that `X-Dev-User` is rejected when it is off.
7. **One host name for local development.**
   - Cookies are scoped by host name, not port, so the UI, the API and the IdP must all be reached through the same name.
   - Locally that name is `127.0.0.1`. `localhost` costs about 5 s per server-side call on Windows, because IPv6 is tried first.
   - After sign-in, the API redirects to the configured `LEARNTRACK_UI_URL`.
8. **Local IdP.** `ghcr.io/navikt/mock-oauth2-server:3.0.1` runs in compose under the `oidc` profile. It supports discovery, S256 PKCE and an interactive login form, where any user name becomes the `sub`.
9. **Key handling.** If OIDC is configured and `SESSION_ENCRYPTION_KEY` (32 bytes, base64) is missing or malformed, the API refuses to start.

## Consequences
- Positive: the browser never sees a token. A database leak exposes neither replayable session IDs nor readable IdP tokens without the key.
- Positive: switching to a real IdP needs only environment changes.
- Negative:
  - an extra round trip to PostgreSQL per API call to resolve the session;
  - the UI must be opened on the same host name as the API;
  - `GET /auth/logout` can be triggered cross-site; it only signs the user out.
- Not done here:
  - signing out of the IdP itself (RP-initiated logout);
  - token refresh;
  - key rotation (a single key for now). Changing the key does not end sessions, because a session is resolved by its hash alone; it only makes the stored IdP tokens unreadable;
  - roles beyond Learner.

## Follow-ups (slice B and later)
- **RLS:**
  - FORCE ROW LEVEL SECURITY on tenant tables, bound to `set_config('app.current_tenant_id', …, true)`;
  - a separate `NOSUPERUSER NOBYPASSRLS` application role, because the Docker `learntrack` user is a superuser and bypasses RLS;
  - a pre-tenant lookup path for the `users` and `auth_sessions` tables.
- Roles (Platform Admin, Tenant Admin, Manager/Auditor, Learner), RP-initiated logout, refresh-token use, and key rotation with a key ID stored per row.
