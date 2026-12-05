# TODO

- [ ] Add list of standard learning sources

## Plan: learning sources

### Decided (project owner, 2026-12-05)
- Sources are providers with links, stored in the database. Details: `docs/ADRs/ADR_20_Learning_Sources.md`.
- One table `learning_providers` with a `scope` column (`platform` / `tenant` / `user`).
- Entries in use are archived, not deleted.
- Users manage their own list. Tenant Admins and Platform Admins manage separate lists.
- Each level gets its API and admin UI.
- No content types. The starting platform list below is confirmed.

### Open
- Managers who see a member's activities also see the names of that member's own sources: acceptable?
- Where are platform list changes audited?

### Proposed by the working session (in ADR-20, change before building)
- UI label "Learning source", code name `provider`.
- Stable `code` per entry; fixtures, seed and MS Learn import refer to it.
- Starting list kept in one place in code; migration inserts a frozen copy.
- Archived entries are hidden from pickers and still shown on old activities. Unused entries can be deleted.

### Also assumed (not in ADR-20 unless noted there)
- A learner picks from: platform + own organisation + own entries. Personal workspaces have no organisation list.
- The field on an activity is optional.
- No per-tenant hiding of platform entries in this round.

### Starting platform list (confirmed; URLs not opened to check them)
| Name | URL |
|---|---|
| Microsoft Learn | https://learn.microsoft.com |
| ISC2 | https://www.isc2.org |
| ISACA | https://www.isaca.org |
| PMI | https://www.pmi.org |
| CompTIA | https://www.comptia.org |
| Coursera | https://www.coursera.org |
| Udemy | https://www.udemy.com |
| Pluralsight | https://www.pluralsight.com |

"Other" is not an entry: users add their own instead.

### 0. Decision record
- [x] ADR-20 with a Discussion section, plus its row in `docs/ADRs/README.md`.

### 1. Database
Run against PostgreSQL 19 on 2026-12-05: 232 tests passed, 3 skipped (mock sign-in provider not running).
- [x] Migration `0006_learning_providers` and `tests/test_learning_providers.py` (constraints, user and tenant
      deletion).
- [x] Downgrade to 0005 and upgrade again on the test database.
- [x] Platform list in `backend/domain/providers.py`, frozen copy inserted by the migration.
- [x] `LearningProvider` model and `provider_id` in `backend/models/tables.py`.
- [x] Verified in the container stack (2026-12-05): `app_user` can read and write `learning_providers`.

### 2. Backend and API
- [x] `GET /providers` (merged list, archived included) and one visibility filter for list and save.
- [x] On activity save, reject a `provider_id` the caller cannot see. An activity that already has a
      since-archived provider still saves.
- [x] `provider_id` in `ACTIVITY_FIELDS` and `backend/api/schemas.py`.
- [x] MS Learn import sets Microsoft Learn on imported activities (platform list only).
- [x] JSON export includes the visible providers.
- [ ] Routes: `/providers/mine` (any user), `/admin/providers` (Tenant Admin), `/platform/providers`
      (Platform Admin).
- [ ] Validate links in the API (`http` / `https`, length limits); the database already refuses others.
- [ ] Audit tenant and platform changes. `TeamService.audit` files events under the actor's tenant by default;
      where platform changes go is open (see above).
- [ ] "Reset demo data" removes own providers. In `WorkspaceStore.wipe()` delete activities before providers,
      or the foreign key refuses (the seed's tenant move calls `wipe()` too).

### 3. UI
- [x] `list_providers` in the `Repository` protocol, `api_repo.py` and `mock_repo.py`.
- [x] Roadmap: picker in the activity form, grid column, filter, search, link on cards and in the edit dialog.
- [ ] Editing methods in the repositories, `mock_team.py` included. In the mock store, platform and tenant lists
      sit outside per-persona data so switching personas keeps them.
- [ ] Settings: new "Learning sources" tab for own entries, with platform and organisation entries read-only.
- [ ] Organisation page: tab for the tenant list. Platform page: section for the platform list.
- [ ] Add sources to `fixtures/personas/*.json` and `fixtures/tenants/kestrel.json`. Needs code-to-id lookup in
      both the seed and the mock: a `provider` key in a fixture is ignored today.

### 4. Tests and docs
- [x] Slice 1: isolation between organisations, archived entries, mock and API parity, grid changes, import.
- [x] Migration up and down.
- [ ] Isolation between users' own entries; role checks on all admin routes; reset tests.
- [ ] README and `docs/MANUALLY_TESTING.md`.

### Suggested order
1. ADR-20, database, platform list, read API, picker on the roadmap.
2. Own list (Settings).
3. Tenant and platform admin lists.

Not in scope: syncing or importing from providers (FR-3), and merging with the credential "Issuer" list.

Git stays read-only for the assistant (ADR-14): the project owner commits.
