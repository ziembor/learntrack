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
- **Decided (project owner, 2026-11-29):** the next certifying bodies after ISC2 are **ISACA** and **PMI**.
- **Done (2026-11-29):** `ISACA_PROFILE` and `PMI_PROFILE` added. The model was extended in a backwards-compatible way, with no schema migration:
  - **Requirement tier:**
    - Requirements are looked up by tier, not only by membership. ISC2 tiers are its membership types.
    - ISACA and PMI tiers follow the certification:
      - ISACA core vs Advanced;
      - PMI: PMP/PgMP/PfMP/PBA, the 30-PDU certifications, PMI-PMOCP, CAPM.
    - Cycles keep `membership = member` for those bodies, so the DB CHECK constraint is unchanged.
  - **Two buckets mapped onto groups A/B:**
    - ISACA: ECO-aligned at least 90 of 120, other development at most 30.
    - PMI: Education minimum, Giving Back maximum = total minus the Education minimum.
  - **New optional fields:**
    - unit (CPE/PDU);
    - group labels;
    - annual minimum per calendar year (ISACA 20, or 10 for Advanced);
    - per-tier category caps (PMI "working as a practitioner" 8/4/2);
    - rollover cap and rollover groups (PMI: final 12 months, at most 20/10/5);
    - fee timing: PMI per cycle, ISACA due 31 Dec;
    - no single-activity maximum.
  - **Sources:**
    - ISACA CPE Policy, 2026 edition: the 90/30 split, effective 1 January 2027.
    - PMI CCR Handbook, last updated April 2026.
  - **Not modelled:**
    - ISACA's *annual* activity limits (mentoring 10 h, committees/contributions 20 h) are not tracked across a year; only a single claim is capped at 20.
    - PMI Talent Triangle minimums (8 per area for PMP) are not tracked.
    - Assumption: PMI-CP, PMI-CPMAI and PMI-PMOCP share the ACP practitioner cap of 4.
    - Fee amounts (ISACA 45 USD, PMI 60 USD) are editable suggestions, not verified.
  - **Not yet:** onboarding still offers ISC2 only. ISACA and PMI cycles are added under Settings → CPE cycles.
- **Open:** decide whether profiles should become database rows (phase 2).
