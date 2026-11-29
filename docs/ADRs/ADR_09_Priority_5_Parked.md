# ADR-09: Show priority 5 as "Parked", distinct from status `abandon`

| Field | Value |
|---|---|
| Status | Accepted (confirmed by the project owner on 2026-11-29) |
| Date | 2026-11-29 |
| Deciders | Claude proposed it; the project owner accepted it |
| Related | FR-2; `backend/domain/enums.py` (`Priority`, `PRIORITY_LABELS`) |

## Context
FR-2 defines priorities "0-Urgent to 5-Abandon" and also a status `abandon`. In the roadmap editor, two different "abandon" values would confuse users. They could not tell whether an item is closed or merely deprioritized.

## Discussion
- **Raised by:** the advisor review, as a "real UX ambiguity in the roadmap editor".
- **Options:**
  - Keep both labels as written. This is faithful to the spec but confusing.
  - Relabel priority 5 as **"Parked"**: still open, greyed out, kept off the active list. Status `abandon` stays the only way to close an item.
  - Remove priority 5. This departs from the spec.
- **Also invented:** the labels for priorities 1–4 are not in the spec. Claude chose 1 High, 2 Normal, 3 Low and 4 Someday.
- **Outcome:** "Parked" was implemented and raised as an open question in ADR-01. The project owner accepted it on 2026-11-29 ("Accept Parked").

## Decision
Priority 5 is shown as "5 – Parked". Status `abandon` (and `failed-abandon`) closes an item.

## Consequences
- Positive: one clear meaning per word.
- Negative: the label differs from the requirements text.

## Follow-ups
- Update FR-2 in `req/learntrack_start_req.md` from "5-Abandon" to "5-Parked" when the requirements are next revised.
