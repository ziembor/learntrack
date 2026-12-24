# ADR-18: Phase 5: corporate tenants, the four roles, team views and an append-only audit log

| Field | Value |
|---|---|
| Status | Accepted. Joining by invite is **superseded by [ADR-28](ADR_28_Invites_Need_Consent.md)**; the rest still stands. |
| Date | 2026-11-29 |
| Deciders | Project owner ("Go to phase 5"), main working session |
| Related | ADR-04 (personal learner first), ADR-13 (phase order), ADR-16 (sign-in; RLS skipped), ADR-17 (jobs), req FR-1 |

## Context
FR-1 asks for corporate team tenants next to personal workspaces, with four roles:
- **Platform Admin:** tenant lifecycle.
- **Tenant Admin:** OAuth2 domain mapping, base currency, cost centers, member roles.
- **Manager / Auditor:** team skill matrix, budget summaries, audit package exports.
- **Learner.**

This is the first phase in which a tenant holds more than one user. **Row-level security was skipped by the project owner** (phase 3 slice B), so isolation is enforced in application code only (see "Isolation" below).

## Decision
1. **Roles.**
   - `users.role` is `learner`, `manager` or `tenant_admin`, and each role includes the ones before it. `manager` is the requirements' Manager/Auditor.
   - Platform Admin is a separate global role. It comes only from `LEARNTRACK_PLATFORM_ADMINS` (a comma-separated list of emails or demo logins), checked on every request, never from the UI. The `users.is_platform_admin` column is reserved and unused.
   - An email on that list counts only if the provider marked it verified at the user's last sign-in (`users.email_verified`, refreshed on each sign-in). `preferred_username` and unverified `email` claims never grant anything.
   - In a **personal** tenant the user owns the workspace, but team pages are hidden.
   - A corporate tenant must always keep at least one Tenant Admin. The last one cannot be demoted.
2. **Isolation without RLS.** Every team and admin route goes through one dependency, `require_role(min_role)`, which returns the caller's tenant.
   - A member lookup always filters on `tenant_id = caller.tenant_id AND id = :member`; anything else is a **404**, not a 403, so other tenants' ids are not confirmed.
   - Reading a member's data builds a `WorkspaceStore` for that verified member and reuses the learner methods. Those methods already scope every query by `user_id`.
   - Negative tests cover: same-tenant learners cannot see each other, learners get 403 on team routes, managers get 403 on admin routes, and other tenants' members are 404.
   - Demo reset (`wipe`) now deletes by `user_id`, not `tenant_id`. Resetting one corporate demo user must not erase the team.
3. **Tenant settings belong to the tenant.** In a corporate tenant only a Tenant Admin may change the base currency. The learner profile and the first-run wizard show it read-only.
4. **Joining a corporate tenant happens at first sign-in only:**
   - an **invite** (`tenant_invites`: email + role) wins;
   - otherwise a **domain mapping** (`tenant_domains`: domain + IdP issuer) makes the user a learner. *Changed by [ADR-24](ADR_24_Platform_Admin_Approves_Email_Domains.md): only once a Platform Admin has approved it.*

   Both require the ID token to say `email_verified: true` and, for domains, to come from the mapped issuer. A free-form email claim is not enough. Existing users are never moved automatically.

   *Amended 2026-11-30:* Microsoft Entra ID never sends `email_verified`. Its optional ID-token claim `xms_edov` ("email domain owner verified": the email's domain is verified by the tenant the account lives in) now counts the same way, so Entra users can join by invite or domain and be Platform Admin. In both cases the `email` claim itself must be present; `preferred_username` (Entra's UPN) never counts. The claim is accepted from any issuer: a provider's admin could set `email_verified` anyway, and domain mappings stay pinned to their issuer. See `identity_from_claims` in `backend/auth/oidc.py` and `docs/ENTRA.md`.
5. **Cost centers and budgets.**
   - The `cost_centers` table holds `code`, `name`, `annual_budget` and `currency`; `users.cost_center_id` assigns a member.
   - The budget summary is the members' `employer-budget` spend in the year, normalized to the tenant's base currency with the shared `ws.spend_rows`, compared with the budget (converted to base too).
6. **Skill matrix.**
   - It shows members × knowledge areas, measured in **done hours**: an activity with status `done` counts its real hours if logged, and its expected hours otherwise.
   - A column lists each member's active (not expired) credentials.
   - It covers the whole tenant, with a cost-center filter. The pure rules live in `backend/domain/team.py`.
7. **Audit.**
   - **Audit package:** a Manager can export one member's CPE audit package (the existing zip: claims CSV, evidence files, README of gaps) for a credential.
   - **`audit_events`** is append-only: a trigger rejects UPDATE and DELETE. It records:
     - role and cost-center changes;
     - cost-center and budget edits;
     - domain mappings and invites;
     - tenant creation;
     - currency changes;
     - every audit export (who exported whose package).
   - Updates capture before/after JSON with PostgreSQL 18+/19 `RETURNING to_jsonb(OLD), to_jsonb(NEW)` (verified on the PG19 container).
   - `audit_events.tenant_id` has no foreign key, so the trail survives tenant deletion.
8. **Platform Admin (minimal).** Lists tenants with member counts, and creates a corporate tenant with its base currency, first domain mapping and first Tenant Admin invite.
9. **Mock parity.**
   - A corporate demo tenant, `fixtures/tenants/kestrel.json` ("Kestrel Labs", a fictional company, EUR), has four personas:
     - Morgan, Tenant Admin;
     - Riley, Manager;
     - Kim and Lee, learners.
   - The seeder puts them in one corporate tenant.
   - `MockRepository` team methods read the other members' fixtures, plus session edits.
   - The contract test runs the team checks against both implementations.

## Consequences
- Organisation members share a tenant, so every learner query filters by `user_id` as well as `tenant_id` (evidence through the claim's owner). Evidence blobs are still stored once per tenant, but an upload reports "duplicate" only against the uploader's own files, so no one learns that a colleague holds the same document.
- Positive: the same Repository contract covers learner, team and admin pages; one dependency guards every cross-user read.
- Negative:
  - **without RLS, one forgotten filter leaks data across users or tenants.** The negative tests are the only guard until RLS lands;
  - one tenant per user, so moving someone between tenants is a manual operation;
  - the skill matrix uses hours, not proficiency levels.

## Follow-ups
- RLS (phase 3 slice B) becomes more valuable now: a second layer under `require_role`.
- Moving members between tenants, deactivating members, and per-team (not per-cost-center) manager scopes.
