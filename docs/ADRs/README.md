# Architectural Decision Register (ADR)

This folder records every architectural and direction-setting decision for LearnTrack, together with the discussion that led to it.

## How to use this register
- One file per decision: `ADR_NN_Short_Title.md`. Numbers are never reused.
- A decision is never edited away. To change direction, write a new ADR that **supersedes** the old one, and set the old one's status to `Superseded by ADR-NN`.
- Every ADR has a **Discussion** section: the question raised, the options put on the table, who raised it, and what was chosen. Record it even when the answer seems obvious.
- Status values: `Proposed` → `Accepted` → (`Deprecated` | `Superseded by ADR-NN`). Use `Open` for a question that has been raised but not decided.

## Register

| ID | Title | Status | Date | Area | Supersedes / changes |
|---|---|---|---|---|---|
| [ADR-01](ADR_01_Planning.md) | Milestone 1 plan: UX-first clickable learner prototype | Accepted | 2026-11-29 | Plan | baseline |
| [ADR-02](ADR_02_Use_ADR_Register.md) | Keep an Architectural Decision Register | Accepted | 2026-11-29 | Process | — |
| [ADR-03](ADR_03_UX_First_Delivery.md) | Deliver end-user experience before infrastructure | Accepted | 2026-11-29 | Direction | Re-orders req §3 (9 containers) |
| [ADR-04](ADR_04_Personal_Learner_First.md) | First persona: personal single learner | Accepted | 2026-11-29 | Scope | Defers FR-1 corporate roles |
| [ADR-05](ADR_05_Clickable_Mock_First.md) | Clickable Streamlit mock behind a repository interface | Accepted | 2026-11-29 | Architecture | Defers NFR-3/NFR-4 for M1 |
| [ADR-06](ADR_06_PostgreSQL_Only_Queue_And_Blobs.md) | PostgreSQL-only queue and blob storage (no Celery, Redis, MinIO) | Accepted | 2026-11-29 | Architecture | Overrides `req/code_layout.txt` |
| [ADR-07](ADR_07_Configurable_CPE_Rule_Profiles.md) | Configurable CPE rule profiles, ISC2 first | Accepted | 2026-11-29 | Domain | Refines FR-4 |
| [ADR-08](ADR_08_Pure_Python_Domain_Layer.md) | CPE and FX logic as a pure-Python domain layer | Accepted (exam retake rule superseded by ADR-21) | 2026-11-29 | Architecture | — |
| [ADR-09](ADR_09_Priority_5_Parked.md) | Show priority 5 as "Parked", distinct from status `abandon` | Accepted | 2026-11-29 | UX | Relabels FR-2 "5-Abandon" |
| [ADR-10](ADR_10_Board_Without_Drag_Drop.md) | Roadmap board without drag-and-drop in M1 | Accepted | 2026-11-29 | UX | — |
| [ADR-11](ADR_11_Persona_Fixtures_And_Mock_Login.md) | Persona fixtures and a persona switcher instead of login | Accepted (path changed by ADR-15) | 2026-11-29 | Prototype | Changes ADR-01 fixture layout |
| [ADR-12](ADR_12_Python_Tooling_And_Packaging.md) | Python ≥3.13 with uv and an installable package | Accepted (dependencies superseded by ADR-15) | 2026-11-29 | Tooling | Drops pydantic from M1 deps |
| [ADR-13](ADR_13_Phase_Order_And_PG19_Verification.md) | Phase order after M1; verify PG19-specific claims first | Accepted | 2026-11-29 | Roadmap | — |
| [ADR-14](ADR_14_Git_Read_Only_For_Assistant.md) | Git is read-only for the AI assistant | Accepted | 2026-11-29 | Process | — |
| [ADR-15](ADR_15_Phase_2_FastAPI_And_PostgreSQL.md) | Start phase 2: FastAPI on PostgreSQL, alongside the mock | Accepted | 2026-11-29 | Architecture | Supersedes ADR-12 dependency list; changes ADR-11 fixture path |
| [ADR-16](ADR_16_Phase_3_OIDC_Sign_In.md) | Phase 3 sign-in: OIDC with PKCE in the API, encrypted server-side sessions | Accepted (slice A; RLS open) | 2026-11-29 | Security | Replaces the X-Dev-User sign-in outside local dev; follows ADR-15 |
| [ADR-17](ADR_17_Phase_4_PostgreSQL_Job_Queue.md) | Phase 4: PostgreSQL job queue, worker and scheduler (FX sync, expiry alerts, maintenance) | Accepted (slice A; PDF catalog open; alert uniqueness superseded by ADR-22) | 2026-11-29 | Architecture | Records ADR-13 PG19 checks: ON CONFLICT DO SELECT and REPACK (CONCURRENTLY) verified, with limits |
| [ADR-18](ADR_18_Phase_5_Corporate_Tenants_And_Roles.md) | Phase 5: corporate tenants, four roles, team views and an append-only audit log | Accepted (app-level isolation; RLS still open; joining by invite superseded by ADR-28) | 2026-11-29; amended 2026-11-30 | Security / Scope | Lifts ADR-04 deferral of FR-1 corporate roles; extends ADR-16 first sign-in. *Amended 2026-11-30:* Entra's `xms_edov` claim counts as a verified email (with an `email` claim), so Entra users can join organisations and be Platform Admin |
| [ADR-19](ADR_19_Phase_6_Container_Stack_And_Operations.md) | Phase 6: nine-container stack, least-privilege roles, pgbouncer and encrypted incremental backups | Accepted (WAL streaming, real TLS and a real Entra tenant test open) | 2026-11-29; amended 2026-11-30 | Operations / Security | Closes ADR-13 PG19 checks (lz4, io_method, virtual generated columns, plan advice). *Amended 2026-11-30:* opt-in mock OpenID provider in the stack (profile `oidc`, `http://oidc.localhost:8090`); Microsoft Entra ID setup as the real provider ([docs/ENTRA.md](../ENTRA.md): single tenant, Web client with a secret, optional claims `email` and `xms_edov`), with the ADR-18 amendment |
| [ADR-20](ADR_20_Learning_Sources.md) | Learning sources: provider lists for the platform, each tenant and each learner, in one scoped table | Accepted (visibility and platform audit open) | 2026-12-05 | Domain / Data | Adds the first part of the FR-1 global catalog |
| [ADR-21](ADR_21_Exam_Claims_Use_Pass_Dates.md) | An exam earns CPE once, checked against its pass date | Accepted (credential scope and undated exams to be confirmed) | 2026-12-24 | Domain / Data | Supersedes the exam retake rule of ADR-08 |
| [ADR-22](ADR_22_Expiry_Alerts_Per_Expiry_Date.md) | Expiry alerts repeat for each expiry date | Accepted | 2026-12-24 | Architecture | Supersedes the alert uniqueness rule of ADR-17 |
| [ADR-23](ADR_23_Several_CPE_Cycles_Per_Certification.md) | Several CPE cycles per certification, with automatic rollover | Accepted | 2026-12-24 | Domain / Data | Uses the rollover rule of ADR-08 |
| [ADR-24](ADR_24_Platform_Admin_Approves_Email_Domains.md) | A Platform Admin approves email domains | Accepted | 2026-12-24 | Security | Changes the domain mapping of ADR-18 |
| [ADR-25](ADR_25_CI_And_Ruff.md) | GitHub Actions runs the tests, and Ruff checks the code | Accepted | 2026-12-24 | Tooling | Adds the CI job ADR-12 asks for |
| [ADR-26](ADR_26_Personal_Development_Items.md) | Personal development items: skills and practices in four perspectives | Accepted (starter lists to be reviewed) | 2026-12-24 | Domain / UX | Adds to the roadmap; adds a team view to ADR-18 |
| [ADR-27](ADR_27_Releases_From_Tags.md) | A version tag publishes a GitHub release | Accepted | 2026-12-24 | Operations | Builds on ADR-25 |
| [ADR-28](ADR_28_Invites_Need_Consent.md) | Invited people accept first, and members can be removed | Accepted | 2026-12-24 | Security | Supersedes the joining by invite of ADR-18 |
| [ADR-29](ADR_29_Pinned_Images_And_Content_Security_Policy.md) | Pinned container images and a Content-Security-Policy | Accepted | 2026-12-24 | Security / Operations | Extends the container stack of ADR-19 |
| [ADR-30](ADR_30_Trusted_Email_Domains.md) | Listed email domains count as verified for a provider that does not say | Proposed | 2026-12-26 | Security | Adds to the verified-email rule of ADR-18 |

## Open questions (not yet decided)

| Raised in | Question | Owner |
|---|---|---|
| ADR-07 | Confirm the ISC2 placeholder numbers (cycle totals 120/15, Group A minimum 90/15, caps: books 5, magazine articles 2, whitepapers 1) against the current ISC2 CPE handbook. The ISACA (45 USD) and PMI (60 USD) fee amounts are unverified suggestions too. | Project owner |
| ADR-17 | PDF catalog parsing needs a real input: a sample PDF course catalog, whose layout the requirements don't describe. Nothing is built against invented formats. | Project owner |
| ADR-19 | Sign in once against a real Microsoft Entra tenant (`docs/ENTRA.md`, step 7c). Everything up to that point was verified with the mock provider. Needs a tenant where you can register an app. | Project owner |
| ADR-20 | Learning sources: is it acceptable that Managers see the names of a member's own sources; where are platform list changes audited? | Project owner |
| ADR-26 | Review the starter lists for skills and practices (`backend/domain/development_catalog.py`): are the items, suggested perspectives and targets right? They are the assistant's drafts. | Project owner |

### Resolved

| Raised in | Question | Answer | Date |
|---|---|---|---|
| ADR-01 | Is "Parked" the right wording for priority 5? | Yes ("Accept Parked"); see ADR-09 | 2026-11-29 |
| ADR-01 | Are the dashboard KPIs the right ones? | Yes, as built after the dashboard redesign | 2026-11-29 |
| ADR-01, ADR-07 | Which certifying body comes after ISC2? | ISACA and PMI; both profiles are built (ADR-07) | 2026-11-29 |
| ADR-16, ADR-18 | Turn on row-level security? | Skipped by the project owner ("No, skip. Go to next phase"); isolation stays in the API. Kept as a follow-up in ADR-19. | 2026-11-29 |

## Template

```markdown
# ADR-NN: <Title>

| Field | Value |
|---|---|
| Status | Proposed / Accepted / Superseded by ADR-NN |
| Date | YYYY-MM-DD |
| Deciders | <who decided> |
| Related | ADR-xx, requirement ids (FR-n / NFR-n) |

## Context
What problem or tension prompted this decision.

## Discussion
- **Question raised:** …
- **Options considered:** A (pros/cons), B (pros/cons), …
- **Outcome:** who chose what, and why.

## Decision
The decision, stated in one or two sentences.

## Consequences
- Positive: …
- Negative / trade-offs: …

## Follow-ups
- …
```
