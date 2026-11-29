# ADR-10: Roadmap board without drag-and-drop in M1

| Field | Value |
|---|---|
| Status | Accepted |
| Date | 2026-11-29 |
| Deciders | Claude proposed it in the plan; the project owner approved the plan |
| Related | `req/code_layout.txt` ("Kanban planner"); ADR-01 roadmap screen |

## Context
`code_layout.txt` promises a "Kanban planner" on the roadmap page. Streamlit (1.67 installed) has no native drag-and-drop board.

## Discussion
- **Raised by:** the advisor review: "check that before promising it".
- **Options:**
  - A custom Streamlit component, or a third-party board component, for drag-and-drop. It needs JavaScript and maintenance.
  - **A columns-based board.** One `st.columns` column per status group, with cards and a "Move to" selector on each card.
- **Outcome:** a columns-based board in M1, with drag-and-drop deferred.

## Decision
The board shows six status groups: Planned (planned, prepare), Booked (paid), In progress (it-happens-now), On hold (postponed, failed-rework), Done, and Closed (failed-abandon, abandon). Cards are moved with a selector. The groups are defined in `backend/domain/enums.py::STATUS_GROUPS`.

## Consequences
- Positive: no custom frontend code, and it works today.
- Negative: moving a card takes two clicks instead of one drag.

## Follow-ups
- Revisit drag-and-drop after the mock has been reviewed, if users want it.
