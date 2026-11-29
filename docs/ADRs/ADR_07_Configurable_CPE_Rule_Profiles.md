# ADR-07: Configurable CPE rule profiles, ISC2 first

| Field | Value |
|---|---|
| Status | Accepted |
| Date | 2026-11-29 |
| Deciders | Project owner (answered a planning question) |
| Related | FR-3, FR-4; ADR-08; `backend/domain/cpe_rules.py` |

## Context
FR-4 lists cycle and cap rules without naming the certifying body. The rules are: 3-year member and 1-year associate cycles, AMF, a 90-day grace period, 6-month Group A rollover, 0.25 increments, a 10-CPE work-project cap, a 40-CPE single-activity maximum, and a limit of 250 words. The vocabulary ("Group A", "Knowledge Vault", "Security Briefings", "Think Tank") matches **ISC2**.

## Discussion
- **Observation (Claude):** these look like ISC2 rules. Other bodies, such as ISACA, have different cycles and caps.
- **Question asked:** "How should CPE policies be modelled?"
- **Options:**
  - **Configurable, ISC2 first** (recommended). A `RuleProfile` per certifying body.
  - **ISC2 only, hardcoded.** Simpler, but adding another body would mean code changes.
- **Outcome:** configurable, with ISC2 first.

## Decision
`RuleProfile` (a frozen dataclass) holds:
- the increment, single-activity maximum and per-category caps;
- the categories that require a summary, and the word limit;
- cycle years and required totals per membership type;
- the Group A minimum, grace days, rollover window and retention months.

`ISC2_PROFILE` is the first instance. Profiles are looked up by body in `PROFILES`, and cycles carry a `body` field.

## Consequences
- Positive: another body means adding data, not code.
- Negative: some ISC2 numbers are **not in the requirements** and are placeholders, marked in the code: cycle totals 120/15, Group A minimum 90/15, book cap 5, magazine-article cap 2, whitepaper cap 1.

## Follow-ups
- **Open:** confirm the placeholder values against the current ISC2 CPE handbook.
- **Open:** choose the next body (ISACA?) and decide whether profiles should become database rows (phase 2).
