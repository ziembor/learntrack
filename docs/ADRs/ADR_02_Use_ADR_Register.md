# ADR-02: Keep an Architectural Decision Register

| Field | Value |
|---|---|
| Status | Accepted |
| Date | 2026-11-29 |
| Deciders | Project owner |
| Related | All ADRs |

## Context
The requirements (`req/learntrack_start_req.md`, `req/code_layout.txt`) are ambitious and partly contradict each other. Planning already changed direction several times: UX before infrastructure, a mock before a backend, and PostgreSQL-only instead of Celery/Redis/MinIO. Without a record, the reasons for these turns get lost.

## Discussion
- **Question raised (project owner):** "Register all our discussion and change directions in docs/ADRs, in ADR (Architectural Decision Register) format, and use that format for the discussion too."
- **Options considered:**
  - Keep only the plan file. It is quick, but it loses the alternatives and the reasons.
  - Write one ADR per decision, with a register index. This is traceable and supports supersession.
- **Outcome:** an ADR per decision. Each ADR includes a Discussion section, and `README.md` serves as the register.

## Decision
Every architectural or direction-changing decision gets an ADR in `docs/ADRs/`. It records the discussion, the options, the outcome and the consequences, and is listed in the register.

## Consequences
- Positive: new contributors can see why the code looks the way it does. Changes of direction are explicit, through supersession.
- Negative: there is a small overhead per decision.

## Follow-ups
- Add a new ADR whenever a decision in milestone review changes direction. Examples: the "Parked" wording, or the next certifying body.
