# ADR-28: Invited people accept first, and members can be removed

| Field | Value |
|---|---|
| Status | Accepted |
| Date | 2026-12-24 |
| Deciders | Project owner, main working session |
| Related | **Supersedes the joining by invite of ADR-18**; ADR-24 (email domains); migration 0014 |

## Context
A review against the OWASP Top 10 found two gaps. A Tenant Admin could invite any email address, and that person joined the organisation at their first sign-in without being asked, where managers see their learning data. And nobody could be taken out of an organisation.

## Discussion
- **Question raised:** how should an invited person join?
  - **Outcome:** the assistant proposed an "Accept" or "Decline" step at sign-in, and the project owner approved it with the fixes for version 0.4.1.
- **Question raised:** how does someone leave?
  - **Outcome:** the assistant proposed "Remove member", which also ends their sessions. The project owner approved it with the same fixes.
- **Technical points:** chosen by the working session; the project owner has not discussed them one by one.
  - Learning data belongs to the learner. It moves with them into the organisation and out of it again.
  - Someone who leaves gets a personal workspace, and their shared development items become private. Activities that used the organisation's learning sources get the learner's own copy of the source.
  - An invite also works for someone who already has a personal workspace, not only at the first sign-in. A member of another organisation is not offered it.
  - An approved email domain still joins people without a question, because the domain belongs to the organisation. An invite for such a person only sets the role.
  - Nobody can remove themselves, so an organisation always keeps a Tenant Admin.

## Decision
An invite joins nobody by itself. The person with that verified email is asked after signing in, and joins only if they accept. A Tenant Admin can remove any other member. The person is signed out and keeps their data in a personal workspace. Joining, declining and removing are written to the organisation's audit log.

## Consequences
- Positive: nobody's learning data becomes visible to an organisation they did not choose, and access ends when someone leaves.
- Negative / trade-offs: the organisation loses sight of a removed person's CPE evidence, so an audit pack must be downloaded before. The audit log keeps the name and email of a removed member. Downgrading migration 0014 deletes declined invites, because the old schema would make them active again.

## Follow-ups
- Let members leave an organisation on their own.
