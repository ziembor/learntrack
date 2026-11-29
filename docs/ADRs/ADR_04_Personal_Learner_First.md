# ADR-04: First persona is the personal single learner

| Field | Value |
|---|---|
| Status | Accepted |
| Date | 2026-11-29 |
| Deciders | Project owner (answered a planning question) |
| Related | FR-1 (four roles), ADR-03, ADR-13 phase 5 |

## Context
FR-1 defines four tenant-scoped roles: Platform Admin, Tenant Admin, Manager/Auditor and Learner. It covers both corporate tenants and personal workspaces. A UX-first milestone has to pick whose experience comes first.

## Discussion
- **Question asked:** "Which user should milestone 1 serve first?"
- **Options:**
  - **Personal learner** (recommended). Roadmap, credentials, CPE, evidence and dashboard. This is the core value, and every other role builds on learner data.
  - **Corporate team.** It adds the Tenant Admin and Manager views (skill matrix, budgets) to M1, which makes it much larger.
- **Outcome:** personal learner.

## Decision
M1 serves a single learner in a personal workspace. The Admin page is a placeholder. Manager and Tenant Admin features move to phase 5.

## Consequences
- Positive: smaller scope, and the core journeys get full attention.
- Negative: multi-tenant UX (role switching, team views) is not validated until phase 5. Data shapes must still carry `tenant_id` and `user_id` later.
