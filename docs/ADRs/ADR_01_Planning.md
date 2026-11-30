# LearnTrack — UX-first plan (Milestone 1: clickable learner prototype)

| Field | Value |
|---|---|
| ADR | ADR-01 |
| Status | Accepted (plan approved 2026-11-29) |
| Date | 2026-11-29 |
| Deciders | Project owner; Claude drafted it |
| Related | ADR-03 to ADR-14 record the individual decisions in this plan. ADR-11 and ADR-12 record where the implementation departs from it. |

## Context
`req/learntrack_start_req.md` describes LearnTrack Pro: a multi-tenant platform with a Streamlit UI, a FastAPI backend, PostgreSQL 19 as the only store (blobs, queue, sessions), OIDC, and 9 containers. `req/code_layout.txt` sketches the repo. Today the repo holds only a README ("Simple self-learning tracker"), a LICENSE and `req/`.

You want to start with the **end-user experience**. Decisions made:
- **Persona:** a personal single learner first. Manager and Admin views come later.
- **Approach:** a **clickable Streamlit mock first**, backed by fixture data with no backend, to check the screens and journeys before building infrastructure.
- **Queue and blobs:** the requirements doc wins, so Postgres only. Celery, Redis and MinIO in `code_layout.txt` are dropped, and the layout is corrected later.
- **CPE rules:** a configurable **rule profile per certifying body**. ISC2 ships first: 3-year member and 1-year associate cycles, AMF, Group A, 0.25 increments, caps, 6-month rollover.

To keep throwaway low, the mock sits behind a **repository interface**, so phase 2 swaps in an HTTP client without rewriting pages. CPE and FX logic is written once as pure Python under `backend/domain/` and reused by the real API later.

## Learner journeys (what milestone 1 must let a user do)
1. **First run:** choose a display name, base currency (PLN/EUR/USD), and certifying bodies tracked (ISC2). A dev "persona switcher" in the sidebar replaces login.
2. **Plan my roadmap:** add or edit activities in a grid. Fields: type, title, code, delivery method, level, knowledge area, status, priority, dates, cost and currency, funding source, pathway. Move items through statuses on a board view.
3. **See my credentials:** a list of active and expiring certs with credential number and earn/expiry dates. A renewal timeline. "Import MS Learn transcript" is mocked by loading a sample transcript fixture with a preview → confirm step.
4. **Claim CPE with evidence:** log a CPE entry against a cycle and attach a PDF/receipt (mock upload kept in session). Live validation shows increment rounding, per-entry caps, the 40-CPE max, duplicates, and already-passed exams. A ≤250-word project summary field.
5. **Dashboard at a glance:** cycle progress against the requirement, CPE burn-up, upcoming expirations (90/60/30 days), AMF due, and spend normalized to the base currency, split by funding source.

## Screens (follows `code_layout.txt` `app_ui/pages/`)
| Page | User sees / does | Data needed (repo methods) |
|---|---|---|
| `main.py` | `st.navigation`, sidebar persona switcher, base-currency badge | `get_profile()`, `list_personas()` |
| `01_dashboard.py` | KPI tiles (CPE earned/required, days to next expiry, spend YTD), CPE burn-up (Plotly), expiry list, spend by funding | `cycle_summary()`, `list_credentials()`, `spend_summary()` |
| `02_roadmap.py` | Tab "Grid" (`st.data_editor` with select columns for the enums); tab "Board" built from `st.columns`, one per status group, with cards and a move selectbox. Streamlit has no native drag-drop, so drag-drop is deferred. | `list_activities()`, `upsert_activity()` |
| `03_credentials.py` | Cert cards, renewal timeline (Plotly), "Import transcript" dialog (`st.dialog`): preview diff → confirm | `list_credentials()`, `preview_transcript_import()`, `apply_import()` |
| `04_cpe_vault.py` | CPE entry form with a live rule check, evidence uploader, entries table, rollover tracker | `list_cpe_entries()`, `validate_cpe()`, `add_cpe_entry()`, `attach_evidence()` |
| `05_admin.py` | **Deferred.** Placeholder only, saying it is coming in a later phase. | — |

Enum UX: the status `abandon` closes an item. Priority `5-Abandon` is shown as **"5 – Parked"** (greyed out, still open) so the two don't look the same. This is noted as an open question to confirm.

## Files to create (milestone 1)
- `app_ui/main.py`, `app_ui/pages/01..05_*.py` (as above)
- `app_ui/data/repository.py`: a `Protocol` with the methods in the table, plus `get_repo()` factory chosen by env `LEARNTRACK_DATA=mock|api`
- `app_ui/data/mock_repo.py`: loads `app_ui/fixtures/*.json` into `st.session_state`. Edits persist for the session, with an optional "Export my data" JSON download.
- `app_ui/fixtures/`: `profile.json`, `activities.json` (about 25 realistic items covering every type and status), `credentials.json`, `cpe_entries.json`, `fx_rates.json`, `mslearn_transcript_sample.json`
- `app_ui/components/`: shared widgets (KPI tile, status badge, activity card)
- `backend/domain/enums.py`: activity types, statuses, priorities, delivery methods, levels and knowledge areas from FR-2
- `backend/domain/cpe_rules.py`: `RuleProfile` dataclass and `ISC2_PROFILE`. Pure functions `round_increment`, `validate_entry`, `cycle_progress`, `rollover`.
- `backend/domain/fx.py`: `normalize(amount, ccy, base, rates)`
- `tests/domain/test_cpe_rules.py`, `tests/domain/test_fx.py` (pytest, table-driven)
- `pyproject.toml` (Python 3.13; streamlit>=1.42, plotly, pydantic v2, pytest), README "Run the prototype" section
- Fix `req/code_layout.txt`: remove Celery, Redis and MinIO, and point to the PG queue/BYTEA design.

## Later phases (order, kept short)
2. **FastAPI + single Postgres:** `backend/routers` implements the same repository contract. Add `api_repo.py` (httpx). Alembic schema from §4 (uuidv7 PKs, RLS). Dev-login stub.
3. **Real auth:** OIDC + PKCE (Entra first) and the encrypted `auth_sessions` table.
4. **Background work:** PG queue (SKIP LOCKED + LISTEN/NOTIFY), real MS Learn sync, PDF catalog parse, scheduler (FX, expiry alerts).
5. **Corporate tenant:** Tenant Admin and Manager pages, team skill matrix, budgets, audit export.
6. **Ops hardening:** 9-container compose, pgbouncer, read-only non-root containers, incremental backups, REPACK jobs.
   - Check PG19-specific claims (ON CONFLICT DO SELECT, REPACK CONCURRENTLY, pg_plan_advice/pg_stash_advice, virtual generated columns) against the PG19 release notes before relying on them.

## Verification (milestone 1)
- `pytest tests/domain`: CPE rounding to 0.25, the 10-CPE work-project cap, the 40-CPE max, duplicate block, rollover window, and FX normalization.
- `streamlit run app_ui/main.py`, then click through journeys 1–5 in the browser pane:
  - edit a grid row and see the change on the board and the dashboard;
  - import the sample transcript and see new certs and expiry alerts;
  - add a CPE entry over the cap and see the warning;
  - upload a PDF and see it listed;
  - switch base currency and see the spend totals change.
- Git stays read-only by your global rule: no commits or pushes. You commit.

## Open items to confirm during review of the mock
- ~~Is the "Parked" wording for priority 5 right?~~ **Confirmed** by the project owner on 2026-11-29 (see ADR-09).
- ~~Are the dashboard KPIs the right ones?~~ **Confirmed** by the project owner on 2026-11-29: the dashboards are OK as built after the dashboard redesign (KPI tiles, attention items, agenda, CPE burn-up, expiries, spend by funding in base currency, real effort).
- ~~Should ISACA or other bodies come next after ISC2?~~ **Decided** by the project owner on 2026-11-29: ISACA and PMI, both built (see ADR-07).
