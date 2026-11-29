# learnTracker
Simple self-learning tracker: a personal learning roadmap, the credentials you hold, and the CPE credits that keep them valid.

The target architecture (LearnTrack Pro: FastAPI, PostgreSQL 19, OIDC, multi-tenant) is described in [`req/`](req/).
Development started with the **end-user experience**:

- **Milestone 1:** a clickable Streamlit prototype on demo data (`LEARNTRACK_DATA=mock`, the default).
- **Phase 2:** the same UI on a FastAPI backend with PostgreSQL 19 (`LEARNTRACK_DATA=api`).
- **Phase 4 (in progress):** background work in PostgreSQL: a job queue, a worker and a scheduler for daily ECB exchange rates, credential expiry alerts and weekly maintenance (see [ADR-17](docs/ADRs/ADR_17_Phase_4_PostgreSQL_Job_Queue.md)).
- **Phase 3 (in progress):** real sign-in with OpenID Connect (Authorization Code + PKCE, see [ADR-16](docs/ADRs/ADR_16_Phase_3_OIDC_Sign_In.md)). Row-level security comes next.

Needs [uv](https://docs.astral.sh/uv/) and Python 3.13+. API mode also needs Docker.

## Run the prototype (no database)

```powershell
uv sync
uv run streamlit run app_ui/main.py
```

Pick a demo user in the sidebar:

- **Alex**: a learner with history (roadmap, ISC2 CISSP cycle, Microsoft certs, CPE claims).
- **Sam**: an empty workspace that starts with the first-run flow.

Edits live only in your browser session. Use **Export** in the sidebar to download them as JSON, and **Reset** to start over.
Set `LEARNTRACK_TODAY=YYYY-MM-DD` to view the demo as of another date.

## Run with the API and PostgreSQL

1. Start PostgreSQL 19. This also creates an empty `learntrack_test` database for the tests.

   ```powershell
   docker compose up -d
   ```

2. Create the tables and load the demo users.

   ```powershell
   uv run alembic upgrade head
   ```

   ```powershell
   uv run python -m backend.seed
   ```

3. Start the API. It serves interactive docs at http://127.0.0.1:8000/docs.

   ```powershell
   uv run uvicorn backend.api.app:app --port 8000
   ```

4. In a second terminal, start the UI in API mode.

   ```powershell
   $env:LEARNTRACK_DATA = "api"; uv run streamlit run app_ui/main.py
   ```

Edits are now saved in PostgreSQL. **Reset** in the sidebar reloads the demo user's sample data. `uv run python -m backend.seed --reset` reloads all demo users.

## Background jobs

API mode can run two more processes, each in its own terminal:

```powershell
uv run python -m backend.worker
```

```powershell
uv run python -m backend.scheduler
```

- **The worker** runs queued jobs. It wakes up instantly through PostgreSQL `LISTEN`/`NOTIFY`, and also checks every 30 seconds. You can run several: `FOR UPDATE SKIP LOCKED` gives each job to one of them.
- **The scheduler** queues the jobs for each period:
  - ECB rates every working day after 16:30 Europe/Berlin;
  - expiry alerts at 06:00;
  - maintenance on Sunday at 03:00.

  Each job has a key naming its period, so restarting the scheduler or running a second one never queues a period twice.

| Job | What it does |
|---|---|
| `fx.sync` | Fetches the ECB daily reference rates (per 1 EUR) and saves PLN, EUR and USD. **Settings → Currency & rates → Refresh rates now** queues one on demand. |
| `alerts.expiry` | Creates one notification per credential when it reaches 90, 60 and 30 days before expiry. The sidebar shows "N new alerts". |
| `maintenance` | Deletes old finished jobs and read notifications, runs `REPACK (CONCURRENTLY)` on the queue tables, and runs `VACUUM` on the session tables. |

Failed jobs retry with growing delays (30 s, 1 min, 2 min, and so on) and are marked `dead` after their last attempt. A worker that stops mid-job loses its lease, and the job runs again. For a one-off run, `--once` runs every due job (worker) or queues this period's jobs (scheduler), then exits. In mock mode there is no worker: alerts are computed on the fly, and "refresh" keeps the demo rates.

## Sign in with OIDC

With an issuer configured, the API runs the sign-in itself:

1. The UI links to `/auth/login`.
2. The API sends the browser to the identity provider with PKCE.
3. The provider returns to `/auth/callback`, which validates the ID token and sets an HttpOnly `lt_session` cookie.

The UI reads that cookie on the server and calls the API with it. Tokens never reach the browser; the database stores them AES-256-GCM encrypted, next to a hash of the session id. The first sign-in creates a personal workspace and opens the first-run wizard.

**Try it locally** with the bundled mock provider. It accepts any user name; the claims box takes e.g. `{"email": "you@example.test", "name": "Your Name"}`.

1. Start PostgreSQL and the mock provider.

   ```powershell
   docker compose --profile oidc up -d
   ```

2. Create the tables (once per new migration).

   ```powershell
   uv run alembic upgrade head
   ```

3. Start the API with OIDC. Any 32 random bytes in base64 work as the key. This command makes a fresh one at each start. Existing sessions stay valid, but the provider tokens stored with them can no longer be decrypted; nothing reads those tokens yet.

   ```powershell
   $k = New-Object byte[] 32; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($k); $env:SESSION_ENCRYPTION_KEY = [Convert]::ToBase64String($k); $env:OIDC_ISSUER_URL = "http://127.0.0.1:8080/learntrack"; $env:OIDC_CLIENT_ID = "learntrack-local"; $env:LEARNTRACK_COOKIE_SECURE = "false"; uv run uvicorn backend.api.app:app --host 127.0.0.1 --port 8000
   ```

4. In a second terminal, start the UI in API mode. It notices that the API uses OIDC and shows a sign-in screen.

   ```powershell
   $env:LEARNTRACK_DATA = "api"; uv run streamlit run app_ui/main.py --server.port 8502
   ```

5. Open **http://127.0.0.1:8502**, not `localhost`. The session cookie belongs to the API's host name, so the UI, the API and the provider must all use the same one. On Windows `localhost` also adds seconds to every server-side call.

**A real provider** needs only settings:

| Provider | Value for `OIDC_ISSUER_URL` |
|---|---|
| Microsoft Entra ID | `https://login.microsoftonline.com/<tenant-id>/v2.0` |
| Google | `https://accounts.google.com` |
| Okta | `https://<your-org>.okta.com` (or a custom authorization server) |

Register `<LEARNTRACK_PUBLIC_API_URL>/auth/callback` as the redirect URI, then set `OIDC_CLIENT_ID` and `OIDC_CLIENT_SECRET`. Keep `LEARNTRACK_COOKIE_SECURE` on behind HTTPS. GitHub sign-in is not OpenID Connect (it issues no ID token), so it is not supported yet.

Settings use the `LEARNTRACK_` prefix and can live in a `.env` file:

| Variable | Default | Purpose |
|---|---|---|
| `LEARNTRACK_DATA` | `mock` | UI data source: `mock` or `api` |
| `LEARNTRACK_API_URL` | `http://127.0.0.1:8000` | Where the UI finds the API |
| `LEARNTRACK_DATABASE_URL` | `postgresql+asyncpg://learntrack:learntrack@127.0.0.1:5432/learntrack` | API and Alembic database |
| `LEARNTRACK_DEV_LOGIN` | on unless OIDC is set | Accept the `X-Dev-User` demo sign-in header |
| `OIDC_ISSUER_URL` | not set | Turns on OIDC sign-in (also read as `LEARNTRACK_OIDC_ISSUER_URL`) |
| `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` | not set | The app registration at the provider; the secret is optional for public clients |
| `SESSION_ENCRYPTION_KEY` | not set | 32 random bytes, base64. Required with OIDC; the API refuses to start without it |
| `LEARNTRACK_PUBLIC_API_URL` | `http://127.0.0.1:8000` | The API address the browser uses; the callback is `<this>/auth/callback` |
| `LEARNTRACK_UI_URL` | `http://127.0.0.1:8502` | Where the browser lands after sign-in and sign-out |
| `LEARNTRACK_COOKIE_SECURE` | `true` | Set `false` only for plain-HTTP local development |
| `LEARNTRACK_SESSION_IDLE_MINUTES`, `LEARNTRACK_SESSION_MAX_HOURS` | `120`, `12` | Session idle and absolute limits |
| `LEARNTRACK_TODAY` | today | Pin the reference date |
| `LEARNTRACK_PLATFORM_ADMINS` | empty | Comma-separated emails (or demo users) with the Platform Admin role |

> **Not ready for a network yet.** Without OIDC, the API trusts an `X-Dev-User: <demo user>` header. Tables have `tenant_id`, but row-level security is not on (it was skipped). Isolation relies on the API's checks. Keep the API on localhost.

## Run the full container stack

`deploy/` holds the production shape from the requirements: nine containers, each read-only and (apart from PostgreSQL and pgbouncer, which drop to their own users) running as UID 10001. It is separate from the development `docker-compose.yml` above and has its own volumes.

```powershell
pwsh deploy/init-env.ps1
```

```powershell
docker compose -f deploy/docker-compose.yml up -d --build
```

Then open https://localhost:8443. The certificate is Traefik's self-signed default, so the browser warns until you mount a real one. The HTTP port (8081) redirects to the same host on port 8443, so change `HTTPS_PORT` and `PUBLIC_URL` together, and use the host name from `PUBLIC_URL` (the session cookie is scoped to it).

| Container | Does |
|---|---|
| `reverse-proxy` | Traefik: TLS 1.3 only, security headers, rate limits on `/api` and `/auth`. The only published port, on 127.0.0.1. |
| `streamlit-ui` | The UI. Reaches only the API: no database, no internet. |
| `backend-api` | FastAPI, as `app_user` through pgbouncer. |
| `worker-sync`, `scheduler` | Background jobs (see above). The worker's `LISTEN` and maintenance use a direct connection. |
| `db-migrator` | Runs once: migrations, then `backend/ops/grants.sql`. The only container with the owner password. |
| `pgbouncer` | Transaction pooling. |
| `postgres-db` | PostgreSQL 19. Not published to the host. |
| `db-backup` | Encrypted full plus incremental backups, daily by default. |

**Secrets.** `init-env.ps1` writes random passwords and the session key to `deploy/.env`, and an age key pair to `deploy/secrets/`. Both are git-ignored.
- The backup container only gets the public key, so it can't read the backups.
- **Move `deploy/secrets/backup-identity.txt` somewhere safe.** It is the only way to restore.

**Sign-in.** Set `OIDC_ISSUER_URL`, `OIDC_CLIENT_ID` and `OIDC_CLIENT_SECRET` in `deploy/.env`. The issuer URL must be reachable from both the browser and the API container.

The demo sign-in is off in the stack. For a local demo only, set `LEARNTRACK_DEV_LOGIN=true` and `LEARNTRACK_SEED_DEMO=true`. Then anyone who can reach the port can act as any demo user.

**Restore.** Restore a backup chain into an empty volume, then start PostgreSQL 19 on it:

```powershell
docker run --rm --entrypoint sh -v learntrack-stack_pg_backups:/backups:ro -v ${PWD}/deploy/secrets:/secrets:ro -v restored:/restore learntrack-backup:local -c 'restore.sh /backups/$(cat /backups/CURRENT) /secrets/backup-identity.txt /restore/data'
```

The volume must be writable by UID 10001. Sign-in sessions are not in backups, so everyone signs in again after a restore.

## Organisations and roles

A workspace is either **personal** (one learner, who administers it) or an **organisation**. In an organisation each person has one role, and each role includes the ones below it:

| Role | Sees |
|---|---|
| Learner | Their own learning pages. The base currency is the organisation's and read-only. |
| Manager / Auditor | Also **Team**: the skill matrix by knowledge area, budgets per cost center, and CPE audit packs for any colleague. Every export is logged. |
| Tenant Admin | Also **Organisation**: roles and cost centers, email domains and invites, the base currency, and the audit log. An organisation always keeps at least one Tenant Admin. |
| Platform Admin | Also **Platform**: every workspace, and new organisations. Set by the operator in `LEARNTRACK_PLATFORM_ADMINS` (comma-separated emails or demo users), never from the UI. |

**Who joins an organisation.** It happens only at someone's first OIDC sign-in, and only when the provider says the email is verified:
- an invite for that email joins them with the invited role;
- otherwise, an email domain the organisation mapped to that sign-in provider joins them as a Learner;
- everyone else gets a personal workspace.

**Demo organisation.** *Kestrel Labs* (EUR) has four demo users: Morgan (Tenant Admin), Riley (Manager / Auditor), and Kim and Lee (Learners). It has two cost centers, SEC and CLOUD, and `kestrel.example` is mapped to the local mock provider. To try the domain join, sign in at the mock provider with claims like `{"email": "pat@kestrel.example", "email_verified": true}`. The `learntrack-ui` and `learntrack-api` launch configurations make `alex` a Platform Admin.

The audit log is append-only: database triggers refuse `UPDATE`, `DELETE` and `TRUNCATE` on `audit_events`. Row-level security is still not on. Isolation between organisations comes from the API's role checks, and a member of another organisation is always "not found". See [ADR-18](docs/ADRs/ADR_18_Phase_5_Corporate_Tenants_And_Roles.md).

## Tests

```powershell
uv run pytest
```

`tests/test_repository_contract.py` runs the same checks against the mock and against the real API on the `learntrack_test` database. The API half is skipped when PostgreSQL isn't running. Point `LEARNTRACK_TEST_DATABASE_URL` elsewhere if needed.

`tests/test_jobs.py` checks the queue against PostgreSQL: dedupe, concurrent claims, leases, retries, `NOTIFY` and the handlers. It never calls the real ECB.

`tests/test_team.py` covers roles and isolation between users and organisations: 403/404 on every team route, the last-admin rule, the append-only audit log, and joining by invite or domain.

`tests/test_auth.py` runs the whole sign-in flow against the mock provider. It is skipped unless `docker compose --profile oidc up -d` is running.

## Layout

| Path | What |
|---|---|
| `app_ui/main.py` | Entry point, navigation, demo-user switcher, onboarding |
| `app_ui/pages/` | Dashboard, Roadmap (board + grid), Credentials (MS Learn import), CPE & evidence, Settings |
| `app_ui/data/repository.py` | Data contract used by every page, plus `get_repo()` (mock or api) |
| `app_ui/data/mock_repo.py`, `app_ui/data/api_repo.py` | Fixture-backed and HTTP implementations |
| `backend/domain/` | Pure business rules: enums, CPE rule profiles (ISC2 first), FX, workspace logic shared by both modes |
| `backend/api/` | FastAPI app (`/api/v1/...`) and request schemas |
| `backend/jobs/`, `backend/worker.py`, `backend/scheduler.py` | Job queue, job handlers (ECB FX, expiry alerts, maintenance), worker and scheduler processes |
| `backend/auth/` | OIDC sign-in: PKCE and token crypto, provider client, sessions, `/auth/*` routes |
| `backend/services/store.py` | Database operations for one signed-in user |
| `backend/models/`, `backend/migrations/` | SQLAlchemy models and the Alembic schema (uuidv7 keys, BYTEA evidence vault) |
| `backend/seed.py`, `fixtures/` | Demo data |
| `tests/` | Domain rules, grid conversion, mock repo, and mock-vs-API contract tests |

CPE rules come from one profile per certifying body: ISC2, ISACA and PMI (PDUs). The ISACA numbers follow ISACA's CPE Policy (2026 edition), and the PMI numbers follow the CCR Handbook (April 2026). See ADR-07 for what is not modelled.
ISC2 numbers that the requirements do not state (cycle totals, Group A minimums, book and article caps) are placeholders in `backend/domain/cpe_rules.py`. Check them against the current ISC2 CPE handbook.
