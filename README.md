# learnTracker
Simple self-learning tracker: a personal learning roadmap, the credentials you hold, and the CPE credits that keep them valid.

The target architecture (LearnTrack Pro: FastAPI, PostgreSQL 19, OIDC, multi-tenant) is described in [`req/`](req/).
Development started with the **end-user experience**:

- **Milestone 1:** a clickable Streamlit prototype on demo data (`LEARNTRACK_DATA=mock`, the default).
- **Phase 2:** the same UI on a FastAPI backend with PostgreSQL 19 (`LEARNTRACK_DATA=api`).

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

3. Start the API. It serves interactive docs at http://localhost:8000/docs.

   ```powershell
   uv run uvicorn backend.api.app:app --port 8000
   ```

4. In a second terminal, start the UI in API mode.

   ```powershell
   $env:LEARNTRACK_DATA = "api"; uv run streamlit run app_ui/main.py
   ```

Edits are now saved in PostgreSQL. **Reset** in the sidebar reloads the demo user's sample data. `uv run python -m backend.seed --reset` reloads all demo users.

Settings use the `LEARNTRACK_` prefix and can live in a `.env` file:

| Variable | Default | Purpose |
|---|---|---|
| `LEARNTRACK_DATA` | `mock` | UI data source: `mock` or `api` |
| `LEARNTRACK_API_URL` | `http://localhost:8000` | Where the UI finds the API |
| `LEARNTRACK_DATABASE_URL` | `postgresql+asyncpg://learntrack:learntrack@localhost:5432/learntrack` | API and Alembic database |
| `LEARNTRACK_DEV_LOGIN` | `true` | Accept the `X-Dev-User` demo sign-in header |
| `LEARNTRACK_TODAY` | today | Pin the reference date |

> **Dev sign-in only.** The API trusts an `X-Dev-User: <demo user>` header. Tables have `tenant_id`, but row-level security is not on yet. Both change in phase 3 (OIDC + RLS), so don't expose this API on a network.

## Tests

```powershell
uv run pytest
```

`tests/test_repository_contract.py` runs the same checks against the mock and against the real API on the `learntrack_test` database. The API half is skipped when PostgreSQL isn't running. Point `LEARNTRACK_TEST_DATABASE_URL` elsewhere if needed.

## Layout

| Path | What |
|---|---|
| `app_ui/main.py` | Entry point, navigation, demo-user switcher, onboarding |
| `app_ui/pages/` | Dashboard, Roadmap (board + grid), Credentials (MS Learn import), CPE & evidence, Settings |
| `app_ui/data/repository.py` | Data contract used by every page, plus `get_repo()` (mock or api) |
| `app_ui/data/mock_repo.py`, `app_ui/data/api_repo.py` | Fixture-backed and HTTP implementations |
| `backend/domain/` | Pure business rules: enums, CPE rule profiles (ISC2 first), FX, workspace logic shared by both modes |
| `backend/api/` | FastAPI app (`/api/v1/...`) and request schemas |
| `backend/services/store.py` | Database operations for one signed-in user |
| `backend/models/`, `backend/migrations/` | SQLAlchemy models and the Alembic schema (uuidv7 keys, BYTEA evidence vault) |
| `backend/seed.py`, `fixtures/` | Demo data |
| `tests/` | Domain rules, grid conversion, mock repo, and mock-vs-API contract tests |

ISC2 numbers that the requirements do not state (cycle totals, Group A minimums, book and article caps) are placeholders in `backend/domain/cpe_rules.py`. Check them against the current ISC2 CPE handbook.
