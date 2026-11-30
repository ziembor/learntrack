# ADR-19: Phase 6: nine-container stack, least-privilege roles, pgbouncer and incremental backups

| Field | Value |
|---|---|
| Status | Accepted |
| Date | 2026-11-29; amended 2026-11-30 (mock OpenID provider in the stack, Microsoft Entra ID setup) |
| Deciders | Project owner ("Start phase 6"; on 2026-11-30 asked for the mock provider in the stack, the Entra guide and accepting `xms_edov`); Claude proposed the details |
| Related | ADR-06, ADR-13 (PG19 checks), ADR-16, ADR-17, ADR-18 (amended for `xms_edov`); `docs/ENTRA.md`; req NFR-1, NFR-4, §3, §5 |

## Context
Phases 2–5 ran on the host with `uv` against one PostgreSQL container, connecting as its superuser. Req §3 and §5 describe the production shape:
- nine containers, each non-root (UID 10001) with a read-only filesystem;
- three networks, the database network internal;
- Traefik for TLS, pgbouncer in transaction mode;
- a migrator job that runs once at startup;
- encrypted incremental backups.

## Discussion
- **Where the stack lives.** The dev `docker-compose.yml` is used by the tests, by the other Claude session and by the README quick start.
  - Options: replace it, add profiles to it, or give the stack its own folder.
  - Chosen: **`deploy/`**, with its own compose project, volumes and `.env`. Dev stays as it is.
- **One image or five.**
  - The API, UI, worker, scheduler and migrator are one Python package.
  - Chosen: **one `learntrack-app` image**, with a different `command:` per container. Each container still runs one process with its own network scope and its own credentials. The UI container gets no database URL.
  - `db-backup` has its own image (`postgres:19.0-alpine` plus `age`).
- **Database roles.** The app no longer connects as the owner:
  - `migrator_admin` owns the schema and is used only by `db-migrator`;
  - `app_user` gets data access only, through `backend/ops/grants.sql`;
  - `backup_replicator` has `REPLICATION` only.
- **Verified on PG 19.0** (test database, `SET ROLE app_user`):
  - `GRANT MAINTAIN` on a table is enough for `REPACK (CONCURRENTLY)` and `VACUUM`, without owning it. So the maintenance job (ADR-17) runs as `app_user`, and a separate maintenance role isn't needed.
  - Without it, VACUUM silently skips the table with a warning and REPACK errors.
  - `app_user` is refused `UPDATE`, `DELETE` and `TRUNCATE` on `audit_events` (a second lock behind the ADR-18 triggers), and refused DDL.
- **pgbouncer (transaction mode) and asyncpg.** asyncpg uses named prepared statements; behind a transaction pooler those collide between server connections. Two locks:
  - pgbouncer ≥ 1.21 tracks protocol-level prepared statements (`max_prepared_statements`);
  - with `LEARNTRACK_DB_POOLER=true`, the app turns off asyncpg's statement cache and names statements uniquely (the SQLAlchemy recipe).
- **What must bypass pgbouncer.** `LISTEN` holds session state, and `REPACK` and `VACUUM` refuse to run inside a transaction. The worker uses `LEARNTRACK_DIRECT_DATABASE_URL` (straight to `postgres-db`) for both. Nothing else uses session state: there is no `SET`, advisory lock or temp table (checked with grep).
- **Sign-in in the stack fails closed.** Without OIDC, the dev header sign-in used to switch on by itself. Behind a reverse proxy that would let anyone who reaches the port be any demo user, including a Platform Admin. In `deploy/`, `LEARNTRACK_DEV_LOGIN` defaults to `false`, and a demo has to opt in.
- **A mock OpenID provider inside the stack** (added 2026-11-30, compose profile `oidc`, off by default).
  - The API checks that the ID token's issuer equals `OIDC_ISSUER_URL`, and the mock derives its issuer from the address it was called on. The browser (authorize) and `backend-api` (discovery, token) must therefore use one identical URL.
  - Options considered: route the mock through Traefik (the API would then need to trust the self-signed certificate), or use `host.docker.internal` (Docker Desktop only).
  - Chosen: **`http://oidc.localhost:8090`**. Browsers resolve `*.localhost` to loopback, where port 8090 is published. Inside Docker, `oidc.localhost` is a network alias of the mock on `egress_net`, and the container listens on the same port 8090. The mock is never on `backend_net`.
  - The host port is fixed, not a setting: a different published port would give the browser a different issuer from the one the API sees.
  - Windows itself doesn't resolve `*.localhost`; Chromium-based browsers and Firefox do it on their own. Command-line checks call `127.0.0.1:8090` with the header `Host: oidc.localhost:8090`.
  - Turned on with `COMPOSE_PROFILES=oidc` in `deploy/.env`. The container has the same hardening as the app containers (UID 10001, read-only, no capabilities).
  - The demo seed now pins the demo email domains to the configured issuer, also for an existing tenant, so the domain join works with whichever provider the deployment uses.
  - Verified through Traefik: login, then the mock's form, then the callback, the session cookie, `/api/v1/me` and the UI page. A verified `kestrel.example` email joined Kestrel Labs as a Learner; another email got a personal workspace.
- **Microsoft Entra ID as the real provider** (added 2026-11-30; step by step in `docs/ENTRA.md`, by admin center or Azure CLI). Checked against Microsoft Learn and Entra's live discovery document:
  - **Single tenant only.** The issuer is `https://login.microsoftonline.com/<tenant GUID>/v2.0`. The shared `common` and `organizations` endpoints advertise the template issuer `…/{tenantid}/v2.0`, and each token carries the user's own tenant, so the exact issuer check (ADR-16) can't match. A domain name in place of the GUID fails for the same reason. Multi-tenant sign-in would need per-tenant issuer validation: a follow-up.
  - **A confidential Web client.** Entra's token endpoint accepts `client_secret_basic`, which the API sends, and PKCE S256. The discovery document doesn't list PKCE methods, which the API already treats as S256. No API permissions are needed beyond the OpenID scopes `openid email profile`.
  - **Redirect URIs.** The stack's `https://localhost:8443/auth/callback` is accepted as is. Entra allows `http` only for the literal `localhost`, so running from source uses `http://localhost:8000/auth/callback`; `127.0.0.1` is possible only through the app manifest.
  - **No `email_verified`.** Entra never sends it, so before this amendment no Entra user could join an organisation or be Platform Admin. Entra's optional ID-token claim `xms_edov` ("email domain owner verified") now counts the same way, and only together with an `email` claim, never `preferred_username` (ADR-18 amendment; `identity_from_claims` in `backend/auth/oidc.py`). The guide adds the optional claims `email` and `xms_edov`.
  - **Client secret.** At most 24 months; Microsoft recommends under 12. The CLI path in the guide creates one for 6 months, writes it straight into `deploy/.env` without printing it, and rotates it with `--append`. Microsoft recommends certificate or federated credentials over secrets in production; the API supports only a secret today.
  - Verified: 11 unit tests for the verified-email rule. Through the stack with the mock provider sending Entra-shaped tokens:
    - `email` plus `xms_edov` joined Kestrel Labs;
    - `email` without it, and a UPN with `xms_edov`, each got a personal workspace;
    - Platform Admin followed the flag from one sign-in to the next.
  - **Not verified against a real Entra tenant.** The Azure CLI flags were checked against `az` 2.93 `--help`, and the `.env` rewrite on a scratch copy.
- **Networks.** Four instead of the spec's three:
  - `public` carries only Traefik's published ports;
  - `frontend_net` and `backend_net` are both internal;
  - `egress_net` is outbound internet, used only by the API (to reach the OIDC provider) and the worker (ECB rates).
  - So the UI container has no internet access.
- **Traefik.**
  - Uses the file provider; the Docker socket is never mounted.
  - Routing: `/api` and `/auth` go to `backend-api`, everything else (including the Streamlit websocket) to `streamlit-ui`.
  - Rate limiting applies only to `/api` and `/auth`: Streamlit's asset and websocket traffic would trip a global limit.
  - Headers: `X-Frame-Options: SAMEORIGIN`, `nosniff`, a referrer policy and HSTS. There is no strict CSP, because Streamlit needs inline scripts.
  - Traefik runs as UID 10001 on unprivileged ports, published as 127.0.0.1:8443 (HTTPS) and 127.0.0.1:8081 (redirect), until a real certificate and host name are configured.
- **Backups.**
  - `pg_basebackup` takes a weekly full backup and a daily `--incremental` against the previous `backup_manifest`, which `summarize_wal = on` makes possible. Restore runs `pg_combinebackup` over the chain.
  - Data tarballs are encrypted with `age` to a **public key** (`BACKUP_AGE_RECIPIENT`). The backup container can write backups but never decrypt them; the private identity file stays with the operator, made by `deploy/init-env.ps1`. Manifests stay in clear text: the next incremental needs them, and they hold no row data.
  - Continuous WAL archiving (`pg_receivewal`) is a follow-up. Until then, the recovery point is the last backup.
  - UNLOGGED tables (sign-in sessions) come back empty after a restore, so everybody signs in again.
  - `backup.sh` runs each backup as its own process under a lock. A failed run leaves nothing behind: no partial backup, and no unencrypted working copy. `restore.sh` only uses backups whose manifest was published, and the manifest is written last.
  - Verified: one full and two incrementals were restored with `pg_combinebackup` into a throwaway PostgreSQL 19, with row counts equal to the live database. A run with a wrong password logged FAILED and left the volume unchanged.
- **PG19 claims from ADR-13, checked on the `postgres:19.0-alpine` image:**
  - default TOAST compression is `lz4`;
  - `io_method` is `worker`;
  - generated columns are virtual by default (`attgenerated = 'v'`);
  - the `pg_plan_advice` and `pg_stash_advice` modules ship. **Available, not enabled:** nothing needs plan pinning yet, and preloading an unused library is a startup risk with no benefit.

## Decision
Ship the req §5 topology from `deploy/`. Use the role split and grants above, pgbouncer in transaction mode with prepared-statement support, direct connections only for LISTEN and maintenance, fail-closed sign-in, and encrypted full plus incremental backups with a restore script.

*Amended 2026-11-30:*
- An opt-in mock OpenID provider (profile `oidc`) at one URL that the browser and the API share: `http://oidc.localhost:8090`.
- Microsoft Entra ID documented as the real provider: single tenant, Web client with a secret, optional claims `email` and `xms_edov`.
- `xms_edov` is accepted as a verified email.

## Consequences
- Positive:
  - The running app can't change the schema or the audit log.
  - A leaked app password doesn't expose replication or DDL.
  - Backups are encrypted, and daily backups only copy changed blocks.
- Negative:
  - Two compose files to keep in step.
  - The local certificate is Traefik's self-signed default, so browsers warn until a real one is mounted.
  - OIDC inside the stack needs an issuer URL that both the browser and the API container can reach. Verified with the bundled mock provider (profile `oidc`); not yet with a real provider.
  - The mock provider signs anyone in as anyone, so it is only for a local demo. It stays off unless `COMPOSE_PROFILES=oidc` is set.
  - With Entra: only one tenant can sign in; the client secret expires and must be rotated by hand; and a user's email only counts once the tenant admin has verified its domain.

## Follow-ups
- Sign in once against a real Entra tenant, following `docs/ENTRA.md` step 7c.
- Certificate or federated credentials instead of a client secret (`private_key_jwt`), as Microsoft recommends for production.
- Multi-tenant Entra sign-in: validate the issuer against the token's `tid` instead of one fixed value.
- `pg_receivewal` WAL streaming for point-in-time recovery.
- Real TLS certificates (ACME or mounted files) and a public host name.
- Row-level security remains skipped (ADR-16, ADR-18). The `app_user` split is the groundwork, because RLS needs a non-owner role.
