# ADR-08: CPE and FX logic as a pure-Python domain layer

| Field | Value |
|---|---|
| Status | Accepted. The exam retake rule is **superseded by [ADR-21](ADR_21_Exam_Claims_Use_Pass_Dates.md)**; the rest still stands. |
| Date | 2026-11-29 |
| Deciders | Claude proposed it in the plan; the project owner approved the plan |
| Related | ADR-05, ADR-07; FR-2, FR-4; `backend/domain/` |

## Context
The mock UI (ADR-05) and the later FastAPI backend need the same rules: CPE validation, cycle progress, rollover and currency normalization. Writing them twice risks drift.

## Discussion
- **Proposal (plan):** write the rules once in `backend/domain/` with no framework or I/O dependencies. The mock imports them now, and FastAPI imports them in phase 2.
- **Rule interpretations made during implementation.** Recorded here because the requirements were silent:
  - **Increment rounding rounds *down*** to 0.25. A claim is never rounded up, which is the safe choice for audits. The user sees a warning. A value under 0.25 is an error.
  - **Caps and the 40-CPE maximum are blocking errors**, not silent truncation. The user must fix the value.
  - **Duplicate** means the same normalized title, date, category and credential. Editing an entry does not count as a duplicate of itself.
  - **Exam retake:** a claim for an exam code already in the learner's passed exams is blocked.
  - **Group B** counts toward the total only up to `required_total − required_group_a`.
  - **Rollover** is the excess over the requirement, limited to the Group A credits earned in the last 6 months of the cycle.
  - **States:** `complete`, `on-track` (at or above the linear expected pace), `behind`, `grace` (within 90 days after the end) and `lapsed`.
  - **Evidence retention:** cycle end plus 12 months.
  - **FX:** ECB convention, with rates given per 1 EUR and EUR as the pivot. `Decimal` arithmetic, banker's rounding to cents.

## Decision
`backend/domain/{enums,cpe_rules,fx}.py` are pure, typed and table-tested modules (`tests/domain/`). They form the single source of truth for business rules.

## Consequences
- Positive: one implementation, unit-tested without Streamlit or a database (31 domain tests plus 6 mock-repo tests pass).
- Negative: while the mock is in use, the UI imports `backend` directly. This is acceptable until phase 2.

## Follow-ups
- Review the rule interpretations above with the project owner, and supersede this ADR if any change.
