# ADR-13: Phase order after M1; verify PG19-specific claims first

| Field | Value |
|---|---|
| Status | Accepted |
| Date | 2026-11-29 |
| Deciders | Claude proposed it in the plan; the project owner approved the plan |
| Related | ADR-03; req §2 (NFR-1..4), §3–§5 |

## Context
With UX first (ADR-03), the infrastructure in the spec needs an explicit order. The spec also depends on several PostgreSQL 19 features whose exact behaviour comes only from the requirements text.

## Discussion
- **Phase order agreed:**
  1. M1: clickable learner mock (this milestone).
  2. FastAPI and a single Postgres: the same repository contract, Alembic schema from req §4 (uuidv7, RLS), and a dev-login stub.
  3. Real authentication: OIDC with PKCE (Entra first) and the encrypted `auth_sessions` table.
  4. Background work: PG queue (SKIP LOCKED with LISTEN/NOTIFY), real MS Learn sync, PDF catalog parsing, and the scheduler (FX, expiry alerts).
  5. Corporate tenant: Tenant Admin and Manager pages, skill matrix, budgets, audit export.
  6. Operations hardening: the 9-container compose, pgbouncer, read-only non-root containers, incremental backups and REPACK jobs.
- **Risk raised (advisor review):** these features are taken only from the requirements text:
  - `ON CONFLICT DO SELECT`
  - `REPACK (CONCURRENTLY)`
  - `pg_plan_advice` / `pg_stash_advice`
  - virtual generated columns by default
  - the multi-channel LISTEN/NOTIFY improvements
- **Outcome:** keep M1 independent of all of them. Check each against the PostgreSQL 19 release notes before phase 2 relies on it, with a fallback for each, such as `ON CONFLICT DO NOTHING` followed by a `SELECT`.

## Decision
Infrastructure follows phases 2–6 in the order above. PG19-specific features are adopted only after they are verified.

## Consequences
- Positive: no risk from an unverified engine feature in the early phases.
- Negative: some NFR claims, such as WAL amplification savings, wait until phase 2 or later.

## Follow-ups
- Before phase 2, write an ADR recording the PG19 verification results.
