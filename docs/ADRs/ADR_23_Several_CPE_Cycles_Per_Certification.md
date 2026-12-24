# ADR-23: Several CPE cycles per certification, with automatic rollover

| Field | Value |
|---|---|
| Status | Accepted |
| Date | 2026-12-24 |
| Deciders | Project owner, main working session |
| Related | ADR-07 (rule profiles), ADR-08 (rollover rule), ADR-21 (exam claims); FR-4; migration 0011 |

## Context
The database allowed one cycle per learner and certification, and the UI hid certifications that already had one. When a cycle ended, the next one could not be added, and the projected rollover had nowhere to go.

## Discussion
- **Question raised:** how should new cycles work?
  - **Options offered:** several cycles without overlap (recommended by the assistant), or replacing the old cycle.
  - **Outcome:** the project owner chose several cycles without overlap.
- **Question raised:** what happens to credits that roll over?
  - **Options offered:** carry them over automatically (recommended by the assistant), enter them by hand, or only show the projection.
  - **Outcome:** the project owner chose to carry them over automatically.
- **Technical points:** chosen by the working session; the project owner has not discussed them one by one.
  - **A gap.** Rollover goes only into a cycle that starts before the previous one's grace period is over. After a longer gap the certification has lapsed.
  - **Groups.** Rollover keeps its group; group A goes first. ISC2 rolls over group A only.
  - **Chains.** Credits carried in help to meet a cycle's requirement, but are never carried a second time.
  - **Overlap** is checked by the application. The database only refuses two cycles with the same start date. An exclusion constraint would need the `btree_gist` extension.

## Decision
1. A learner can have several cycles per certification. They are told apart by their start date and must not overlap.
2. A claim counts in the cycle its date falls in. A claim outside every cycle is still shown, with a warning.
3. Rollover is calculated from the previous cycle each time, never stored, so editing an old claim updates it.
4. A cycle is *past* when a later one has started and it is complete or beyond its grace period. The dashboard and sidebar leave past cycles out; CPE & evidence and Settings show them.
5. Audit packs, also those of managers, are made per cycle.

## Consequences
- Positive: finished cycles keep their progress and audit pack, and rollover counts.
- Negative / trade-offs: two requests at the same moment could still save overlapping cycles. An unpaid fee of a past cycle shows only in Settings. Downgrading migration 0011 fails while someone has two cycles for one certification.

## Follow-ups
- There is still no way to delete or correct a cycle added by mistake.
