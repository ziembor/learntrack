# ADR-11: Persona fixtures and a persona switcher instead of login

| Field | Value |
|---|---|
| Status | Accepted. The fixture location changed in [ADR-15](ADR_15_Phase_2_FastAPI_And_PostgreSQL.md): files are now in `fixtures/` at the repo root. |
| Date | 2026-11-29 |
| Deciders | Claude, during implementation, within the approved plan |
| Related | ADR-05; **changes ADR-01** (fixture file layout); NFR-3 deferred |

## Context
The mock has no OIDC (NFR-3 is deferred to phase 3). Reviewers still need to see both a learner with history and the first-run onboarding.

## Discussion
- **Plan (ADR-01)** listed separate fixtures: `profile.json`, `activities.json`, `credentials.json` and `cpe_entries.json`.
- **Change made during implementation:** use **one JSON file per persona** under `app_ui/fixtures/personas/`. This lets a reviewer switch between complete, self-consistent workspaces. Shared data stays separate: `fx_rates.json` and `mslearn_transcript_sample.json`.
- **Personas:**
  - `alex`: an active security learner. 25 activities covering every type and status, 5 credentials (one expiring within 30 days), a CISSP member cycle with 12 CPE entries, and evidence that is missing on some entries.
  - `sam`: an empty workspace with `onboarded: false`, used to show the first-run flow.
- **Evidence handling in the mock** mirrors the target `evidence_files`/`evidence_blobs` split (ADR-06). Blobs are stored once per SHA-256, and re-uploading the same file is detected as deduplicated.
- **Reference date:** `LEARNTRACK_TODAY=YYYY-MM-DD` can pin "today", so expiry alerts in demos stay stable.

## Decision
A sidebar persona switcher replaces login in M1. Persona state is copied from fixtures into session state and can be exported as JSON.

## Consequences
- Positive: realistic demos, a reproducible state, and tests (`tests/test_mock_repo.py`) run against the same fixtures.
- Negative: fixture dates are relative to 2026-11-29. They drift unless `LEARNTRACK_TODAY` is set.
- Credential numbers are clearly fake (`DEMO-…`).
