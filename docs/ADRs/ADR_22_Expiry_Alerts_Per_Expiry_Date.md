# ADR-22: Expiry alerts repeat for each expiry date

| Field | Value |
|---|---|
| Status | Accepted |
| Date | 2026-12-24 |
| Deciders | Project owner, main working session |
| Related | **Supersedes the alert uniqueness rule of ADR-17** (decision 7, `alerts.expiry`); `backend/jobs/handlers.py` |

## Context
ADR-17 makes each expiry alert unique by `(user_id, kind, ref_id, threshold)`. Renewing a credential keeps its row, so the alerts of the old expiry date suppressed the alerts of the new one until maintenance deleted them. Maintenance deletes only read notifications, after 180 days, so an unread one suppressed them for good.

## Discussion
- **Question raised:** a source review by the assistant reported the fault and proposed adding the due date to the key.
  - **Outcome:** the project owner asked for this fix.
- **Side effect, not discussed with the project owner:** correcting a wrong expiry date also counts as a new date, so it can alert again. That is wanted: the first alert showed the wrong date.

## Decision
`notifications_once` is unique on `(user_id, kind, ref_id, threshold, due_date)` (migration 0009). Each threshold alerts once per expiry date. The rest of ADR-17 still stands.

## Consequences
- Positive: a renewed credential alerts again before its next expiry.
- Negative / trade-offs: the alert for the old date stays in the list until it is read and cleaned up. Downgrading migration 0009 deletes the older alert of each pair the old key cannot hold.

## Follow-ups
- None.
