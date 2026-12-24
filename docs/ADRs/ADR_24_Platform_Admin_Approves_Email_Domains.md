# ADR-24: A Platform Admin approves email domains

| Field | Value |
|---|---|
| Status | Accepted |
| Date | 2026-12-24 |
| Deciders | Project owner, main working session |
| Related | **Changes the domain mapping of ADR-18**; ADR-16 (sign-in); migration 0012 |

## Context
Any Tenant Admin could map any email domain to their organisation, even a public one such as `gmail.com`. New users with a verified email there would join that organisation, where managers see their learning data.

## Discussion
- **Question raised:** how should a domain be approved?
  - **Options offered:** approval by a Platform Admin (recommended by the assistant), DNS proof, or only refusing public mail domains.
  - **Outcome:** the project owner chose approval by a Platform Admin.
- **Question raised:** what happens to domains that are already mapped?
  - **Options offered:** keep them approved (recommended by the assistant), or review them all.
  - **Outcome:** the project owner chose to keep them approved.
- **Technical points:** chosen by the working session; the project owner has not discussed them one by one.
  - A pending claim does not reserve the domain, so nobody can block its real owner.
  - A domain that a Platform Admin enters when creating an organisation counts as approved.
  - Approvals and refusals are written to the audit log of the organisation concerned.

## Decision
A domain claimed by a Tenant Admin is pending and joins nobody. A Platform Admin approves or refuses it on the Platform page, and can withdraw an approved one. Only one organisation can hold an approved domain per sign-in provider.

## Consequences
- Positive: an organisation can no longer pull in strangers by claiming their mail domain.
- Negative / trade-offs: joining by domain now waits for a person. Withdrawing a domain does not remove people who already joined. Downgrading migration 0012 deletes pending claims, because the old schema would activate them.

## Follow-ups
- Tell Platform Admins about waiting claims; today they see them only on the Platform page.
