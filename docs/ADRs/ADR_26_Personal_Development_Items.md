# ADR-26: Personal development items in four perspectives

| Field | Value |
|---|---|
| Status | Accepted (starter lists to be reviewed by the project owner) |
| Date | 2026-12-24 |
| Deciders | Project owner, main working session |
| Related | ADR-10 (no drag-and-drop); ADR-18 (roles and team views); ADR-20 (lists kept in code); migration 0013 |

## Context
The roadmap plans activities, mostly around certifications. It cannot say which skills a person needs, where the gaps are, or which working practices they want to build. The project owner asked for a roadmap for personal development with skills and practices in four perspectives: yesterday (what I should already know, but there are gaps), today, the coming year and the future.

## Discussion
- **Question raised:** where do the skills and practices come from?
  - **Options offered:** starter lists per role plus own entries (recommended by the assistant), only own entries, or suggestions from an AI model.
  - **Outcome:** the project owner chose starter lists plus own entries.
- **Question raised:** how does an item get its perspective?
  - **Options offered:** the learner chooses it (recommended by the assistant), or it follows from a target date.
  - **Outcome:** the project owner chose that the learner chooses it. Review reminders keep it current.
- **Question raised:** how is progress measured?
  - **Options offered:** a level now and a target level, with a frequency and a state for practices (recommended by the assistant), or a simple status.
  - **Outcome:** the project owner chose levels.
- **Question raised:** who sees a person's items in an organisation?
  - **Options offered:** only the person (recommended by the assistant), sharing item by item, or all managers.
  - **Outcome:** the project owner chose sharing item by item.
- **Technical points:** chosen by the working session and approved with the plan; not discussed one by one.
  - Levels are 0 None, 1 Aware, 2 With help, 3 On my own, 4 Can teach. A skill can also be "not assessed", so a suggestion never shows up as a made-up gap.
  - Nothing changes a level or a perspective automatically. A finished linked activity only asks the learner to look at the level again.
  - Coming year items ask for a review after 90 days, Future items after 180 days.
  - Managers never see notes. The Team page lists only people who share something, and does not say who has private items.

## Decision
A development item is a skill or a practice in one of four perspectives, placed by the learner. Skills have a level now and a target level; practices have a frequency and a state. Items can be linked to roadmap activities. Items are private; in an organisation the learner can share single items, without their notes, with Managers / Auditors and Tenant Admins.

## Consequences
- Positive: gaps are visible without a certification to hang them on, and the roadmap shows what closes them.
- Negative / trade-offs: levels are self-assessed, so they are not comparable between people. The starter lists live in code (`backend/domain/development_catalog.py`) and need a release to change; their codes must never be renamed or reused.

## Follow-ups
- The project owner reviews the starter lists.
- Possible later: lists per organisation, import and export, history of levels, reminders as notifications.
