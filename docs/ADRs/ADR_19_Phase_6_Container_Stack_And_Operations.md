# ADR-19: Phase 6: nine-container stack, least-privilege roles, pgbouncer and incremental backups

| Field | Value |
|---|---|
| Status | Accepted |
| Date | 2026-11-29 |
| Deciders | Project owner ("Start phase 6"); Claude proposed the details |
| Related | ADR-06, ADR-13 (PG19 checks), ADR-16, ADR-17, ADR-18; req NFR-1, NFR-4, §3, §5 |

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
  - The demo seed now pins the demo email domains to the configured issuer, also for an existing tenant, so the domain join works with whichever provider the deployment uses.
  - Verified through Traefik: login, then the mock's form, then the callback, the session cookie, `/api/v1/me` and the UI page. A verified `kestrel.example` email joined Kestrel Labs as a Learner; another email got a personal workspace.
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

## Consequences
- Positive:
  - The running app can't change the schema or the audit log.
  - A leaked app password doesn't expose replication or DDL.
  - Backups are encrypted, and daily backups only copy changed blocks.
- Negative:
  - Two compose files to keep in step.
  - The local certificate is Traefik's self-signed default, so browsers warn until a real one is mounted.
  - OIDC inside the stack needs an issuer URL that both the browser and the API container can reach. Verified with the bundled mock provider (profile `oidc`); not yet with a real provider.

## Follow-ups
- `pg_receivewal` WAL streaming for point-in-time recovery.
- Real TLS certificates (ACME or mounted files) and a public host name.
- Row-level security remains skipped (ADR-16, ADR-18). The `app_user` split is the groundwork, because RLS needs a non-owner role.
