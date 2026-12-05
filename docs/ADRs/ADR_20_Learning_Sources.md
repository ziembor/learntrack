# ADR-20: Learning sources: provider lists for the platform, each tenant and each learner

| Field | Value |
|---|---|
| Status | Accepted (visibility and platform audit open) |
| Date | 2026-12-05 |
| Deciders | Project owner, main working session |
| Related | ADR-18 (tenants, roles, isolation without RLS), ADR-16 (RLS skipped), ADR-05 (mock behind a repository), req FR-1 (global catalog), FR-2 |

## Context
`TODO.md` asks for a list of standard learning sources. Activities record their type, delivery method and funding, but not who provides the learning. FR-1 gives the Platform Admin a global catalog; none exists yet.

## Discussion
- **Question raised:** how should the list work?
  - **Options offered:** a fixed list in code (recommended by the assistant), an admin-managed catalog, or a reference document only.
  - **Outcome:** the project owner chose none of these as offered: "Let user manage list + as separate lists from tenant and platform admins (as database tables + respective admin UI and API)."
- **Question raised:** what is a learning source?
  - **Options offered:** provider names, providers with links, or import feeds (FR-3).
  - **Outcome:** providers with links.
- **Question raised:** how should the three lists be stored?
  - **Options considered:**
    - Three tables: closest to "separate lists as database tables", keeps `tenant_id NOT NULL` where it applies and is simpler to put under RLS; an activity needs three nullable foreign keys or a lookup.
    - One table with a `scope` column: one foreign key, and the lists are separate in the API and UI only; rows without a tenant sit next to tenant rows, which complicates RLS.
  - **Outcome:** the project owner chose one table with `scope`.
- **Question raised:** what happens when someone removes an entry that activities use?
  - **Outcome:** the project owner chose to archive entries that are in use.
- **Question raised:** should an entry list the content types it offers, and is the suggested starting list right?
  - **Outcome:** the project owner: "No content types, starting list is fine".
- **Technical points:** the `provider` naming, the table columns and constraints, stable codes, the single home of the starting list, the isolation and link rules, and auditing of admin changes were proposed by the working session. The project owner has not discussed them one by one; they can be changed before they are built.

## Decision
Learning sources are providers with a link, kept in one table with a `platform`, `tenant` or `user` scope and managed at each level through its own API and UI. An entry that is in use is archived, not deleted.

1. **Naming.** The UI says "Learning source". Code and database say `provider`, because `source` already means the import origin on credentials and the rate feed on `fx_rates`.
2. **Table `learning_providers`:** `id`, `scope`, `tenant_id`, `user_id`, `code`, `name`, `url`, `archived`, `created_at`.

   | Scope | `tenant_id` | `user_id` | Managed by |
   |---|---|---|---|
   | `platform` | empty | empty | Platform Admin |
   | `tenant` | set | empty | Tenant Admin (organisation workspaces only) |
   | `user` | set | set | the learner |

   A CHECK enforces the table above. `code` and `name` (ignoring case) are unique within one list. Because PostgreSQL treats NULLs as distinct, this needs partial unique indexes or `NULLS NOT DISTINCT`.
3. **Activities** get an optional `provider_id`. The foreign key must refuse deleting a referenced provider while still letting a user or tenant be deleted with everything they own (`NO ACTION`, not `RESTRICT`; to be tested).
4. **Archive and delete.** Removing an entry that any activity uses archives it: it leaves the pickers and stays visible on the activities that have it, which can still be saved. An unused entry is deleted.
5. **Stable codes.** Fixtures, the seed and the MS Learn import refer to entries by `code`, never by id or name. A code does not change when an entry is renamed.
6. **Starting platform list:** Microsoft Learn, ISC2, ISACA, PMI, CompTIA, Coursera, Udemy and Pluralsight, without content types. It lives in one place in code (`backend/domain/providers.py`). The mock repository reads it directly; migration 0006 inserts a frozen copy, so real deployments get it without the demo seed.
7. **Isolation.** RLS is still off, so the service layer enforces it. A caller sees platform entries, their tenant's entries and their own. Anything else is a 404, and saving an activity with a provider the caller cannot see is rejected.
8. **Links** must be `http` or `https`.
9. **Audit.** Tenant and platform list changes are written to `audit_events`. Where platform changes are filed is open (below). A learner's own list is not audited.

## Consequences
- Positive: one link from an activity to its source; organisations and learners can add what the platform list lacks.
- Negative / trade-offs:
  - a future RLS policy must handle rows with no tenant, and user rows within a tenant;
  - one missing scope filter leaks entries across tenants or users, so negative tests are the guard;
  - the same provider can appear in more than one list, and the picker shows both;
  - the credential "Issuer" list stays separate and can drift from the provider list.

## Open
- **Platform audit trail.** The audit log is shown per tenant. Filing platform changes under the acting admin's tenant puts them in an unrelated organisation's log, or in a personal workspace where no page shows them. Filing them with no tenant keeps them apart, but needs a view on the Platform page.
- **Visibility.** Managers who see a member's activities would also see the names of that member's own sources. Assumed acceptable until the project owner says otherwise.

## Follow-ups
- Build order: (1) table, platform list, read API and roadmap picker; (2) the learner's own list; (3) tenant and platform admin lists. Details in `TODO.md`.
- Out of scope: importing or syncing from providers (FR-3), hiding platform entries per tenant, merging with the credential issuer list.
