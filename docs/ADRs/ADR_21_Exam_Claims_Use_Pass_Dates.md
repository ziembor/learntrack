# ADR-21: An exam earns CPE once, checked against its pass date

| Field | Value |
|---|---|
| Status | Accepted (credential scope and undated exams to be confirmed) |
| Date | 2026-12-24 |
| Deciders | Project owner, main working session |
| Related | **Supersedes the exam retake rule of ADR-08**; ADR-17 (transcript import); FR-4; `backend/domain/cpe_rules.py` |

## Context
ADR-08 blocks a claim for any exam code in the learner's passed exams. The Microsoft Learn transcript import (ADR-17) fills that list, so after an import even the first claim for an exam was refused. The same exam could also be claimed twice on different dates, because existing claims were not checked.

## Discussion
- **Question raised:** a source review by the assistant reported both faults and proposed: store the pass date, block only later retakes, and check existing claims too.
  - **Outcome:** the project owner asked for this fix.
- **Technical points:** these were chosen by the working session while building it. The project owner has not discussed them one by one.
  - **Exams without a known date** stay blocked, as in ADR-08: a first pass cannot be told from a retake. Importing the transcript again fills in the date.
  - **One claim per exam and credential.** The same exam may still be claimed for two different credentials.
  - **An exam listed twice in a transcript** counts as passed on the earlier date.
  - **Edits.** A claim keeps its own exam code. If the pass date is known, moving the claim to another date is checked like a new claim.

## Decision
1. `passed_exams.passed_on` (nullable, migration 0008) holds the pass date.
2. An exam claim is refused as a retake when the pass date is before the activity date, or when the date is unknown.
3. An exam claim is refused when another claim for the same credential already has that exam code.

The other rules in ADR-08 still stand.

## Consequences
- Positive: an imported exam can be claimed, once.
- Negative / trade-offs: learners with exams recorded before migration 0008 must import their transcript again before they can claim those exams. If an exam was already claimed twice, neither claim can be edited until one is deleted.

## Follow-ups
- Confirm the technical points above with the project owner.
