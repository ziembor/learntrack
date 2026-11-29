# ADR-15: Start phase 2 with a FastAPI backend on PostgreSQL, alongside the mock

| Field | Value |
|---|---|
| Status | Accepted |
| Date | 2026-11-29 |
| Deciders | Project owner, in the main working session. The discussion there is not visible in this register's session, so this ADR was written afterwards from the code on disk. |
| Related | ADR-05, ADR-06, ADR-08, ADR-13 (phase 2); **supersedes the dependency part of ADR-12**; **changes ADR-11** (fixture location) |

## Context
ADR-13 put "FastAPI + single Postgres" as phase 2, after the clickable mock (ADR-05). On the same day, while milestone 1 was being built, phase 2 work started. The API now runs next to the mock instead of replacing it.

## Discussion
- **Trigger:** the project owner gave the go-ahead to start phase 2 work after the mock pages were built.
- **Key choice: keep both data modes.** `LEARNTRACK_DATA=mock|api` selects `MockRepository` or the new `ApiRepository`. `api` needs `LEARNTRACK_API_URL`, which defaults to `http://localhost:8000`. The other options were to replace the mock, or to fork the UI. Keeping both preserves fast UX demos without a database, and puts ADR-05's repository contract to real use.
- **How the contract is protected:** `tests/test_repository_contract.py` runs the same behaviour tests against both the mock and the API with PostgreSQL. API tests are skipped when the test database is not reachable.
- **Shared code moved out of the UI:**
  - Record-level logic moved to `backend/domain/workspace.py`, so the mock and the API compute summaries the same way.
  - Fixtures moved from `app_ui/fixtures/` to the repo root `fixtures/`, loaded by `backend/fixtures.py`, because the database seeder uses them too.
- **What was deliberately left out:**
  - **No RLS yet.** Tables carry `tenant_id`, but the policies arrive with OIDC in phase 3 (see the migration docstring).
  - **Dev sign-in only.** The API trusts an `X-Dev-User: <persona>` header (`LEARNTRACK_DEV_LOGIN`, on by default). The README warns not to expose it on a network.
  - **No PG19-only SQL.** Evidence deduplication uses a SELECT followed by an INSERT per (tenant, sha256), not `ON CONFLICT DO SELECT`, as ADR-13 required. The schema does use PG 18+ features: native `uuidv7()` defaults and a VIRTUAL generated `baseline_cpe`.
- **Local infrastructure:** `docker-compose.yml` runs only `postgres:19.0-alpine`:
  - bound to loopback, with scram-sha-256 and `summarize_wal=on`;
  - an init script `docker/initdb/01-test-database.sql` creates the test database;
  - the API and the UI run on the host with uv.

  The full 9-container topology stays in phase 6.

## Decision
Phase 2 is under way. The components are:
- a FastAPI app (`backend/api/app.py`, routes under `/api/v1`);
- SQLAlchemy 2 async with asyncpg (`backend/models/`, `backend/services/store.py`);
- Alembic migrations (`backend/migrations/`, `alembic.ini`);
- a seeder (`python -m backend.seed [--reset]`);
- an httpx-based `ApiRepository` in the UI.

The mock stays as a supported mode.

## Consequences
- Positive: the UI is proven against a real database through the same contract, and the domain rules stay in one place.
- Positive: phase 3 (OIDC and RLS) has a clear insertion point: `current_store()` in `backend/api/app.py`.
- Negative: two implementations of the repository must be kept in step. The contract test is the guard.
- Negative: until phase 3, the API has no real authentication or tenant isolation and must stay on localhost.
- Changes ADR-12: runtime dependencies now include FastAPI, uvicorn, SQLAlchemy (asyncio), asyncpg, Alembic, httpx, pydantic-settings and python-multipart. Pydantic (via FastAPI and pydantic-settings) is back in use.
- Changes ADR-11: persona fixtures now live in `fixtures/personas/`, not `app_ui/fixtures/personas/`.

## Follow-ups
- Phase 3: OIDC with PKCE, RLS policies bound to `SET LOCAL app.current_tenant_id`, and removal of the dev header in shared deployments.
- Before relying on PG19-specific SQL, record the verification results in a new ADR (ADR-13 follow-up).
- Add a CI job that runs the contract tests against PostgreSQL on Python 3.13.
