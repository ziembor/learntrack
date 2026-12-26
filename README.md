# learnTracker
Simple self-learning tracker: a personal learning roadmap, the skills and practices you want to develop, the credentials you hold, and the CPE credits that keep them valid.

The target architecture (LearnTrack Pro: FastAPI, PostgreSQL 19, OIDC, multi-tenant) is described in [`req/`](req/).
Development started with the **end-user experience**:

- **Milestone 1:** a clickable Streamlit prototype on demo data (`LEARNTRACK_DATA=mock`, the default).
- **Phase 2:** the same UI on a FastAPI backend with PostgreSQL 19 (`LEARNTRACK_DATA=api`).
- **Phase 3:** real sign-in with OpenID Connect (Authorization Code + PKCE, see [ADR-16](docs/ADRs/ADR_16_Phase_3_OIDC_Sign_In.md)). Row-level security was skipped.
- **Phase 4:** background work in PostgreSQL: a job queue, a worker and a scheduler for daily ECB exchange rates, credential expiry alerts and weekly maintenance (see [ADR-17](docs/ADRs/ADR_17_Phase_4_PostgreSQL_Job_Queue.md)).
- **Phase 5:** organisations and roles (see [ADR-18](docs/ADRs/ADR_18_Phase_5_Corporate_Tenants_And_Roles.md)).
- **Phase 6:** the full container stack (see [Run the full container stack](#run-the-full-container-stack) and [ADR-19](docs/ADRs/ADR_19_Phase_6_Container_Stack_And_Operations.md)).

Running from source needs [uv](https://docs.astral.sh/uv/) and Python 3.13+; API mode also needs Docker. The container stack needs only Docker and PowerShell 7.

Three things wait on input from the project owner; see [Open questions](#open-questions).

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
| Microsoft Entra ID | `https://login.microsoftonline.com/<tenant-id>/v2.0`, step by step in [docs/ENTRA.md](docs/ENTRA.md) |
| Google | `https://accounts.google.com` |
| Okta | `https://<your-org>.okta.com` (or a custom authorization server) |
| Stalwart (mail server) | The server's public URL, e.g. `https://mail.example.com`; see [docs/STALWART.md](docs/STALWART.md) (from Stalwart's documentation, not yet tested) |

Register `<LEARNTRACK_PUBLIC_API_URL>/auth/callback` as the redirect URI, then set `OIDC_CLIENT_ID` and `OIDC_CLIENT_SECRET`. Keep `LEARNTRACK_COOKIE_SECURE` on behind HTTPS. GitHub sign-in is not OpenID Connect (it issues no ID token), so it is not supported yet.

Settings use the `LEARNTRACK_` prefix and can live in a `.env` file:

| Variable | Default | Purpose |
|---|---|---|
| `LEARNTRACK_DATA` | `mock` | UI data source: `mock` or `api` |
| `LEARNTRACK_API_URL` | `http://127.0.0.1:8000` | Where the UI finds the API |
| `LEARNTRACK_DATABASE_URL` | `postgresql+asyncpg://learntrack:learntrack@127.0.0.1:5432/learntrack` | API and Alembic database |
| `LEARNTRACK_DEV_LOGIN` | on unless OIDC is set | Accept the `X-Dev-User` demo sign-in header |
| `OIDC_ISSUER_URL` | not set | Turns on OIDC sign-in (also read as `LEARNTRACK_OIDC_ISSUER_URL`) |
| `LEARNTRACK_OIDC_TRUSTED_EMAIL_DOMAINS` | not set | Comma-separated email domains to treat as verified when the provider sends no `email_verified`, such as your own mail server ([ADR-30](docs/ADRs/ADR_30_Trusted_Email_Domains.md)) |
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

`deploy/` holds the production shape from the requirements: nine containers, each read-only and (apart from PostgreSQL and pgbouncer, which drop to their own users) running as UID 10001. It is separate from the development `docker-compose.yml` above: its own compose project (`learntrack-stack`), volumes and `.env`, so both can run side by side.

**You need** Docker (Docker Desktop on Windows) and PowerShell 7 (`pwsh`). Python and uv are not needed: the image installs everything. Run every command below from the repository root.

### 1. Create the secrets (once)

```powershell
pwsh deploy/init-env.ps1
```

This writes `deploy/.env` (random database passwords, the session key, the backup public key) and `deploy/secrets/backup-identity.txt` (the backup private key). Both are git-ignored.
- The backup container only gets the public key, so it can't read the backups.
- **Move `deploy/secrets/backup-identity.txt` somewhere safe, off this machine.** It is the only way to restore a backup.
- The database passwords are set when the database volume is first created. Running `init-env.ps1 -Force` later writes new passwords that the existing database doesn't know; only do that together with a fresh volume (see *Start over* below).

### 2. Choose how people sign in

Edit `deploy/.env`. Out of the box neither option is on, and the UI shows "Sign-in isn't configured yet".

**A local demo** with the demo users (Alex, Sam, the Kestrel Labs team):

```
LEARNTRACK_DEV_LOGIN=true
LEARNTRACK_SEED_DEMO=true
LEARNTRACK_PLATFORM_ADMINS=alex
```

Anyone who can reach the port can then act as any demo user, so keep it to your own machine.

**Real sign-in** with an OpenID Connect provider (see the table under *Sign in with OIDC*; for Microsoft Entra ID follow [docs/ENTRA.md](docs/ENTRA.md), for a Stalwart mail server [docs/STALWART.md](docs/STALWART.md)):

```
OIDC_ISSUER_URL=https://login.microsoftonline.com/<tenant-id>/v2.0
OIDC_CLIENT_ID=<application id>
OIDC_CLIENT_SECRET=<client secret>
LEARNTRACK_PLATFORM_ADMINS=you@example.com
```

Register `https://localhost:8443/auth/callback` (or `<PUBLIC_URL>/auth/callback`) as the redirect URI. The issuer must be reachable from both your browser and the `backend-api` container. Platform Admin by email needs a verified email from the provider.

**Real sign-in against the bundled mock provider** (local only: it signs in anyone as anyone):

```
COMPOSE_PROFILES=oidc
OIDC_ISSUER_URL=http://oidc.localhost:8090/learntrack
OIDC_CLIENT_ID=learntrack-local
LEARNTRACK_SEED_DEMO=true
```

`COMPOSE_PROFILES=oidc` adds a tenth container, `mock-oidc`, published on 127.0.0.1:8090. The issuer in the ID token has to match the URL the API was given, so the browser and the API container must use the same address. `oidc.localhost` is that address: browsers send every `*.localhost` name to this machine, and inside Docker the name is an alias of the mock container. Use a Chromium-based browser or Firefox: they resolve `*.localhost` themselves, while Windows command-line tools such as `curl` don't. Keep the dev provider's address (`127.0.0.1:8080`) out of this setup, because inside a container `127.0.0.1` is the container itself.

On the mock's login page any user name works. Put the email in the claims box, for example `{"email": "pat@kestrel.example", "email_verified": true, "name": "Pat"}`: with `LEARNTRACK_SEED_DEMO=true` the demo domain `kestrel.example` is mapped to this issuer, so Pat joins Kestrel Labs as a Learner. Any other email gets a personal workspace. To be Platform Admin, add that email to `LEARNTRACK_PLATFORM_ADMINS`.

### 3. Build and start

```powershell
docker compose -f deploy/docker-compose.yml up -d --build
```

The first build takes a few minutes. Containers start in order: PostgreSQL, then `db-migrator` (migrations, grants, and the demo data if `LEARNTRACK_SEED_DEMO=true`), then pgbouncer, the API, the UI and Traefik. Check them:

```powershell
docker compose -f deploy/docker-compose.yml ps -a
```

Everything should be `Up` (most also `healthy`), and `db-migrator` should be `Exited (0)`: it runs once per `up` and stops.

### 4. Open it

Open **https://localhost:8443**. The certificate is Traefik's self-signed default, so the browser warns; accept it for this local address. http://localhost:8081 redirects there.

Use the host name from `PUBLIC_URL` (`localhost` by default): the session cookie is scoped to it. To use other ports, set `HTTPS_PORT` and `HTTP_PORT` in `deploy/.env` and change `PUBLIC_URL` to match. The HTTP redirect always points to port 8443, so with another HTTPS port open the HTTPS address directly.

### Everyday commands

| To | Run |
|---|---|
| See logs (all, or one container) | `docker compose -f deploy/docker-compose.yml logs -f` / `... logs -f backend-api` |
| Apply a code change or a new migration | `docker compose -f deploy/docker-compose.yml up -d --build` (the migrator runs again) |
| Apply a change to `deploy/.env` | `docker compose -f deploy/docker-compose.yml up -d` (recreates the containers that use it) |
| Stop, keeping the data | `docker compose -f deploy/docker-compose.yml down` |
| Start over | `docker compose -f deploy/docker-compose.yml down -v` (**deletes the database and the backups**), then `pwsh deploy/init-env.ps1 -Force` if you want new passwords |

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

### Backups

`db-backup` takes a backup when it starts and then every `BACKUP_INTERVAL_SECONDS` (default one day). Each chain is one full backup plus incrementals (`BACKUP_FULL_EVERY`, default 7 backups per chain), and the last `BACKUP_KEEP_CHAINS` chains (default 2) are kept in the `learntrack-stack_pg_backups` volume. Set these in `deploy/.env`.

Take a backup now, and list what is there:

```powershell
docker compose -f deploy/docker-compose.yml exec db-backup backup.sh incr
```

```powershell
docker compose -f deploy/docker-compose.yml exec db-backup ls -lR /backups
```

`backup.sh full` starts a new chain instead. Copy the volume (or `/backups`) off the machine yourself; the stack keeps backups next to the database.

**Restore** a chain into an empty volume, then start PostgreSQL 19 on it:

```powershell
docker run --rm --entrypoint sh -v learntrack-stack_pg_backups:/backups:ro -v ${PWD}/deploy/secrets:/secrets:ro -v restored:/restore learntrack-backup:local -c 'restore.sh /backups/$(cat /backups/CURRENT) /secrets/backup-identity.txt /restore/data'
```

The volume must be writable by UID 10001. Add a sequence number (for example `003`) after `/restore/data` to stop at an earlier backup in the chain. Sign-in sessions are not in backups, so everyone signs in again after a restore. Changes after the last backup are lost: continuous WAL archiving is not set up yet.

### When something goes wrong

- **`run deploy/init-env.ps1`** from compose: `deploy/.env` is missing. Run step 1.
- **A container keeps restarting, or `db-migrator` exited with an error:** `docker compose -f deploy/docker-compose.yml logs db-migrator` (or the container's name).
- **Password authentication failed** after `init-env.ps1 -Force`: the database still has the old passwords. Start over with `down -v`, or put the old values back.
- **"Sign-in isn't configured yet":** set the demo or OIDC values in step 2, then `up -d`.
- **The browser can't open `oidc.localhost`:** use Chrome, Edge or Firefox, or add `127.0.0.1 oidc.localhost` to the hosts file. **"Provider says its issuer is …"**: the browser and the API reached the mock under different addresses; keep `OIDC_ISSUER_URL` exactly as above.
- **Port already in use:** change `HTTPS_PORT` / `HTTP_PORT` (and `PUBLIC_URL`) in `deploy/.env`.

## Organisations and roles

A workspace is either **personal** (one learner, who administers it) or an **organisation**. In an organisation each person has one role, and each role includes the ones below it:

| Role | Sees |
|---|---|
| Learner | Their own learning pages. The base currency is the organisation's and read-only. |
| Manager / Auditor | Also **Team**: the skill matrix by knowledge area, the development items that colleagues chose to share, budgets per cost center, and CPE audit packs for any colleague. Every export and every evidence file opened is logged. |
| Tenant Admin | Also **Organisation**: roles and cost centers, email domains and invites, the base currency, and the audit log. An organisation always keeps at least one Tenant Admin. |
| Platform Admin | Also **Platform**: every workspace, and new organisations. Set by the operator in `LEARNTRACK_PLATFORM_ADMINS` (comma-separated emails or demo users), never from the UI. |

**Who joins an organisation.** An email domain is checked at someone's first OIDC sign-in. Joining always needs an email that the provider marks as verified: `email_verified: true`, or, from Microsoft Entra ID, which never sends that claim, `xms_edov: true` (set up in [docs/ENTRA.md](docs/ENTRA.md), step 4). A provider that sends neither can be trusted for the domains in `LEARNTRACK_OIDC_TRUSTED_EMAIL_DOMAINS`. Set it only where nobody but the provider's administrator can set an address, and never for Microsoft Entra ID. The same verified email is what makes `LEARNTRACK_PLATFORM_ADMINS` apply.
- an email domain the organisation mapped to that sign-in provider joins them as a Learner, once a Platform Admin has approved it (ADR-24). An invite for that email sets their role;
- everyone else gets a personal workspace. If someone invited their email, they are asked whether to join, now or at a later sign-in, and can decline (ADR-28).

**Who leaves.** A Tenant Admin can remove a member. The person is signed out and keeps their learning data in a personal workspace.

**Demo organisation.** *Kestrel Labs* (EUR) has four demo users: Morgan (Tenant Admin), Riley (Manager / Auditor), and Kim and Lee (Learners). It has two cost centers, SEC and CLOUD, and `kestrel.example` is mapped to the local mock provider. To try the domain join, sign in at the mock provider with claims like `{"email": "pat@kestrel.example", "email_verified": true}`. The `learntrack-ui` and `learntrack-api` launch configurations make `alex` a Platform Admin.

The audit log is append-only: database triggers refuse `UPDATE`, `DELETE` and `TRUNCATE` on `audit_events`. Row-level security is still not on. Isolation between organisations comes from the API's role checks, and a member of another organisation is always "not found". See [ADR-18](docs/ADRs/ADR_18_Phase_5_Corporate_Tenants_And_Roles.md).

## Learning sources

A learning source is where an activity is learnt (Microsoft Learn, ISC2, a local meetup). Three lists, one table (ADR-20):

- **Platform**: the starting list (Microsoft Learn, ISC2, ISACA, PMI, CompTIA, Coursera, Udemy, Pluralsight). The Platform Admin changes it on the **Platform** page.
- **Organisation**: the Tenant Admin changes it on the **Organisation** page, under *Learning sources*. Members see it.
- **Your own**: every learner manages theirs in **Settings → Learning sources**.

On the roadmap a learner picks from the platform list, their organisation's list and their own. Removing a source that an activity uses **archives** it: pickers stop offering it, and the activities that have it keep it. An unused source is deleted. Links must start with `http://` or `https://`. Changes to the organisation list are in the audit log; changes to the platform list are not yet (where they belong is still open, see ADR-20).

## Development plan

The **Development** page holds skills and practices in four perspectives that you choose yourself: **Yesterday** (I should already know this, but there are gaps), **Today**, **Coming year** and **Future**. A skill has a level now and a target level (0 None, 1 Aware, 2 With help, 3 On my own, 4 Can teach); a practice has a frequency and a state. Start from the starter lists (`backend/domain/development_catalog.py`) or add your own. Items can be linked to roadmap activities. The page asks you to review Coming year items after 90 days, Future items after 180 days, and any item when a linked activity is finished; it never changes a level itself. In an organisation, items are private until you share them one by one; managers never see your notes. Rules: `backend/domain/development.py`; decision: ADR-26.

## Roadmap import and export

**Import / export** on the Roadmap page exports the whole roadmap as CSV (semicolon-separated, UTF-8 with a BOM) or Excel. Learning sources are written by name, priorities by label. The last column, **Id**, identifies the activity: an import changes the activity with that Id. Rows without an Id, or with an Id that is not on the roadmap (for example a deleted activity, or a file from another roadmap), are added as new activities. Import never deletes. A file with any problem imports nothing; the page lists the problems by row. Files up to 2 MB and 2000 rows. Logic: `app_ui/data/roadmap_io.py`.

## Tests

```powershell
uv run pytest
uv run ruff check .
```

GitHub Actions runs both on every pull request, with PostgreSQL and the mock sign-in provider (`.github/workflows/ci.yml`, ADR-25). There, a missing service fails the run instead of skipping its tests.

`tests/test_repository_contract.py` runs the same checks against the mock and against the real API on the `learntrack_test` database. The API half is skipped when PostgreSQL isn't running. Point `LEARNTRACK_TEST_DATABASE_URL` elsewhere if needed.

`tests/test_jobs.py` checks the queue against PostgreSQL: dedupe, concurrent claims, leases, retries, `NOTIFY` and the handlers. It never calls the real ECB.

`tests/test_team.py` covers roles and isolation between users and organisations: 403/404 on every team route, the last-admin rule, the append-only audit log, and joining by invite or domain.

`tests/test_auth.py` runs the whole sign-in flow against the mock provider. It is skipped unless `docker compose --profile oidc up -d` is running. Its unit tests (which emails count as verified, including Entra's `xms_edov`) always run.

**Version:** the only place to change it is `version` in `pyproject.toml`; then run `uv lock`. The API and the sidebar read it from there (`backend/version.py`). What changed in each version: [docs/ChangeLogs](docs/ChangeLogs/README.md).

`tests/test_pages.py` renders every learner page (Dashboard, Roadmap, Development, Credentials, CPE & evidence, Settings) on the demo data, for a personal learner (Alex) and an organisation learner (Kim), and fails on any exception or error message. Each page is opened through `app_ui/main.py`, as a user reaches it: pages link to each other with `st.page_link`, which only works inside the app's navigation. It also checks that Settings keeps the base currency read-only for organisation members. The organisation pages (Team, Organisation, Platform) are rendered per role in `tests/test_team.py`. These tests need no database.

`tests/test_deploy.py` checks the container stack's compose file without starting it: the nine containers, read-only filesystems and users, published ports, network scopes, pgbouncer settings, and the opt-in mock provider. It is skipped when Docker isn't installed.

### Testing Microsoft Entra sign-in (`xms_edov`)

[docs/ENTRA.md, step 7](docs/ENTRA.md#7-test-xms_edov) tests the verified-email rule at three levels:

1. **Unit tests**, no Docker or Entra:

   ```powershell
   uv run pytest -q tests/test_auth.py -k "verified or upn"
   ```

2. **End to end with the stack's mock provider** (`COMPOSE_PROFILES=oidc`, see *Run the full container stack*, step 2). Sign in at https://localhost:8443 with an Entra-shaped token, using a new email for each case:

   | Claims at the mock's login page | Expected |
   |---|---|
   | `{"email": "pat1@kestrel.example", "xms_edov": true}` | Joins Kestrel Labs as a Learner |
   | `{"email": "pat2@kestrel.example"}` | A personal workspace |
   | `{"preferred_username": "pat3@kestrel.example", "xms_edov": true}` | A personal workspace: a UPN is never a verified email |

   ENTRA.md has the database query to compare them, and the Platform Admin check.
3. **With a real Entra tenant**: check the test user's `mail` and the tenant's verified domains with `az`, make that user Platform Admin, and confirm `email_verified` in the database.

## Open questions

These wait on the project owner. The [ADR register](docs/ADRs/README.md#open-questions-not-yet-decided) tracks them, together with the questions already resolved.

| Question | Why it matters | Where |
|---|---|---|
| Confirm the ISC2 placeholder numbers (cycle totals 120/15, Group A minimum 90/15, caps: books 5, magazine articles 2, whitepapers 1) against the current ISC2 CPE handbook. The ISACA (45 USD) and PMI (60 USD) fees are unverified suggestions too. | The requirements don't state these values, but CPE validation and cycle progress use them. | [ADR-07](docs/ADRs/ADR_07_Configurable_CPE_Rule_Profiles.md), `backend/domain/cpe_rules.py` |
| Provide a sample PDF course catalog. | Catalog parsing (phase 4 slice B) is waiting for it; nothing is built against invented formats. | [ADR-17](docs/ADRs/ADR_17_Phase_4_PostgreSQL_Job_Queue.md) |
| Sign in once against a real Microsoft Entra tenant. | The Entra setup and the `xms_edov` rule are verified only with the mock provider. Needs a tenant where you can register an app. | [docs/ENTRA.md](docs/ENTRA.md), step 7c; [ADR-19](docs/ADRs/ADR_19_Phase_6_Container_Stack_And_Operations.md) |

## Layout

| Path | What |
|---|---|
| `app_ui/main.py` | Entry point, navigation, demo-user switcher, onboarding |
| `app_ui/pages/` | Dashboard, Roadmap (board + grid), Development, Credentials (MS Learn import), CPE & evidence, Settings |
| `app_ui/data/repository.py` | Data contract used by every page, plus `get_repo()` (mock or api) |
| `app_ui/data/mock_repo.py`, `app_ui/data/api_repo.py` | Fixture-backed and HTTP implementations |
| `backend/domain/` | Pure business rules: enums, CPE rule profiles (ISC2 first), FX, workspace logic shared by both modes |
| `backend/api/` | FastAPI app (`/api/v1/...`) and request schemas |
| `backend/jobs/`, `backend/worker.py`, `backend/scheduler.py` | Job queue, job handlers (ECB FX, expiry alerts, maintenance), worker and scheduler processes |
| `backend/auth/` | OIDC sign-in: PKCE and token crypto, provider client, sessions, `/auth/*` routes |
| `backend/services/store.py` | Database operations for one signed-in user |
| `backend/models/`, `backend/migrations/` | SQLAlchemy models and the Alembic schema (uuidv7 keys, BYTEA evidence vault) |
| `backend/seed.py`, `fixtures/` | Demo data |
| `docs/ENTRA.md` | Registering LearnTrack in Microsoft Entra ID (admin center or Azure CLI), filling in `OIDC_*`, and testing `xms_edov` |
| `docs/STALWART.md` | Using a Stalwart mail server as the OpenID Connect provider (untested, from Stalwart's documentation) |
| `docs/ADRs/` | Architecture decision records, one per phase or decision |
| `tests/` | Domain rules, grid conversion, mock repo, mock-vs-API contract tests, page rendering, sign-in, roles, jobs and the container stack |

CPE rules come from one profile per certifying body: ISC2, ISACA and PMI (PDUs). The ISACA numbers follow ISACA's CPE Policy (2026 edition), and the PMI numbers follow the CCR Handbook (April 2026). See ADR-07 for what is not modelled.
ISC2 numbers that the requirements do not state (cycle totals, Group A minimums, book and article caps) are placeholders in `backend/domain/cpe_rules.py`. Check them against the current ISC2 CPE handbook.
