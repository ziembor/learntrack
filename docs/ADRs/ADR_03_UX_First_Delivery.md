# ADR-03: Deliver end-user experience before infrastructure

| Field | Value |
|---|---|
| Status | Accepted |
| Date | 2026-11-29 |
| Deciders | Project owner |
| Related | ADR-01, ADR-05, ADR-13; req §2 (NFR-1..4), §3 (9 containers) |

## Context
The requirements doc is mostly about infrastructure. It covers PostgreSQL 19 features, 9 single-purpose containers, RLS, multi-IdP OAuth 2.1, pgbouncer and incremental backups. Building that first would delay any usable screen by weeks, and the learner workflows would stay unvalidated.

## Discussion
- **Question raised (project owner):** "Start the plan to create the learning tracker, focusing first on end-user experience."
- **Tension identified (Claude and the advisor review):** the spec is infrastructure-heavy, while the request is UX-first. The README calls the product a "simple self-learning tracker", but the spec describes a multi-tenant enterprise platform.
- **Options considered:**
  - Infrastructure first. It matches the spec order, but nobody can use it for weeks.
  - UX first. Learner journeys come first and infrastructure is added in phases behind stable contracts.
- **Outcome:** UX first. Milestone 1 is organised around five learner journeys: first run, roadmap, credentials and import, CPE with evidence, and dashboard.

## Decision
Milestone 1 delivers the learner journeys as working screens. The infrastructure in req §2–§5 is staged into later phases (ADR-13).

## Consequences
- Positive: screens and data shapes can be checked early with real use. Domain rules are tested early.
- Negative: NFR compliance (RLS, OIDC, containers) is not shown in M1. Some UI wiring changes when the API arrives, though ADR-05 limits that.
