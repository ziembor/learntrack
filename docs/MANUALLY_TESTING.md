# Manual test checklist

What the automated tests (`uv run pytest`) can't see: how the pages look and behave when you click through them. Work through the sections that touch what changed; before a release, do them all. Tick each line as you go. Each step says what to do and, after **→**, what you should see.

## 0. Setup

| Run | For sections | How |
|---|---|---|
| **Mock** (no database) | 1–6 | `uv run streamlit run app_ui/main.py`, open http://localhost:8501 |
| **API** (PostgreSQL) | 1–7 | README *Run with the API and PostgreSQL*; also start the worker (`uv run python -m backend.worker`) for 5.3 |
| **Container stack** | 8–9 | README *Run the full container stack*; open https://localhost:8443 in Edge, Chrome or Firefox and accept the certificate warning |

Demo users (sidebar switcher in mock and API mode): **Alex** (personal, full history), **Sam** (empty, first run), **Morgan** (Kestrel Labs, Tenant Admin), **Riley** (Manager / Auditor), **Kim** and **Lee** (Learners). For section 7, Alex must be a Platform Admin: `LEARNTRACK_PLATFORM_ADMINS=alex` (the mock and the `learntrack-ui` / `learntrack-api` launch configurations already do this).

Start each session with **Reset** in the sidebar, so the demo data is fresh.

## 1. First run (Sam)

- [ ] Pick **Sam** → the **Welcome** wizard opens instead of the dashboard; the other pages are not in the sidebar.
- [ ] Enter a display name, choose a base currency (PLN/EUR/USD) and tick ISC2; finish → the Dashboard opens with empty states ("No costs recorded this year." and similar), no errors.
- [ ] Reload the page → Sam stays onboarded (mock: until the browser session ends; API: permanently).

## 2. Dashboard (Alex)

- [ ] Title "Hi Alex"; sections **Needs attention**, **Coming up · 90 days**, **CPE progress**, **Up next**, **Learning effort in <year>**, **Spending in <year>**.
- [ ] **Spending** chart: bars per funding source, split Committed / Planned; hover a bar → amount in the base currency.
- [ ] Change the base currency in **Settings → Profile**, come back → spending totals are in the new currency.
- [ ] Narrow the window to phone width → sections stack, nothing overlaps.

## 3. Roadmap

- [ ] **New activity** → dialog; fill title, type, status, dates, cost and currency → **Add to roadmap** → the card appears on the **Board** in its status column.
- [ ] Open a card → **Edit activity** → change status → **Save changes** → it moves to the other column; the **Grid** tab shows the same value.
- [ ] **Grid**: edit a cell (e.g. priority) → change is kept after switching tabs and back.
- [ ] Priority **5 – Parked** is shown greyed but stays open; status **abandon** closes the item.
- [ ] **Timeline** tab shows items with dates on a time axis.
- [ ] Edit an item → **Delete permanently** → it is gone from Board, Grid and Dashboard.

### 3a. Development (Alex)
- [ ] **Development** shows four columns. **Add from starter lists**, tick two items, change one perspective → both appear as "Not assessed", and the list no longer offers them.
- [ ] Change **Level now** on a card → the number of levels to go changes at once. At the target, **Mark as achieved** appears; the item moves to **Achieved**, and **Reopen** brings it back.
- [ ] **Plan** on a card adds an activity → it is on the Roadmap, and the card counts it. Set that activity to `done` → the card asks whether anything has changed.
- [ ] As **Kim**, edit an item and turn on **Share with my managers**. As **Riley**, **Team → Development** shows that item but not its note. Turn it off again → it is gone.

## 4. Credentials

- [ ] Cards under **Your credentials**, and the **Renewal timeline** chart.
- [ ] **Import MS Learn transcript** → paste your transcript page (Ctrl+A, Ctrl+C on Microsoft Learn, in English) → **Preview** lists new and changed certifications with their exams → **Import** → cards show the exams. Paste it again → “Everything is already up to date”.
- [ ] Paste unrelated text → an error says which table was not found; nothing is imported.
- [ ] **Add credential** → fill name, issuer, dates → saved card. Edit it → **Save changes**; **Remove** deletes it. Use a short name you already have → an error says so.
- [ ] On an expiring credential, **Add renewal to roadmap** → a new item appears on the Roadmap.

## 5. CPE & evidence

### 5.1 Log a claim
- [ ] **Log a claim**: choose the CISSP cycle, enter 1.1 hours → the live check rounds to 1.0 (0.25 steps) before you save.
- [ ] Enter more than the per-entry cap (e.g. 12 for a work project, cap 10) → a warning names the cap; **Save claim** stays disabled while the check fails.
- [ ] A valid claim → **Save claim** → it is listed under **Claims & evidence**; CPE progress on the Dashboard goes up.
- [ ] After importing a transcript, claim a passed exam on its pass date → accepted; claim it again, or on a later date → refused.
- [ ] Pick a date before the cycle started → a warning says the claim will not count; **Save claim** still works.
- [ ] A project summary over 250 words → refused with a message.

### 5.2 Evidence
- [ ] On a claim, upload a PDF → **Attach** → the file is listed; download it → same file opens. Repeat with a name such as `zaświadczenie.pdf` → the name is kept.
- [ ] **Remove file** → it is gone.
- [ ] **Edit or delete** → **Edit CPE claim** dialog; change hours, save; **Delete claim** removes it.
- [ ] **Audit pack** tab → download → a file with the claims and evidence for the cycle.

### 5.3 Background jobs (API mode, worker running)
- [ ] **Settings → Currency & rates → Refresh rates now** → status goes from queued to done within seconds; the "as of" date updates to the latest ECB working day.
- [ ] Stop the worker, click again → the job stays queued; start the worker → it completes.
- [ ] Sidebar shows "N new alerts" when a credential is 90/60/30 days from expiry; opening them marks them read.

## 6. Settings (`05_admin.py`)

- [ ] Five tabs: **Profile**, **CPE cycles**, **Learning sources**, **Currency & rates**, **Your data**.
- [ ] **Profile**: change name and headline → **Save profile** → the Dashboard greeting changes.
- [ ] **CPE cycles** → **Add a CPE cycle** → **Add cycle** → it appears in the CPE claim form's cycle list. Add the same certification again → the start date is the day after the last cycle; overlapping dates → an error names the other cycle.
- [ ] **Your data**: Export downloads JSON; **Reset** asks first, **Yes, reset** restores the demo data.
- [ ] As **Kim**: base currency is read-only, with "Set for everyone at Kestrel Labs by its Tenant Admin"; **Your data** says "You are a Learner at Kestrel Labs".
- [ ] **Learning sources** (as Alex): Krakow security meetups is listed. **Add learning source** with a name and an `ftp://` link → refused. Add a valid one → it appears in the roadmap's picker. Remove it while an activity uses it → toast says "archived", and that activity still shows it.
- [ ] As **Kim**: **Learning sources** lists Kestrel Academy (organisation) and Microsoft Learn etc. (platform) as read-only tables, and Kim's own TryHackMe is editable. Alex's Krakow meetups are not visible.

## 7. Organisations and roles (API mode recommended)

| As | Sidebar shows | Check |
|---|---|---|
| **Kim** (Learner) | no Team, Organisation, Platform | Opening `/team` directly → message "needs the Manager / Auditor role", no data |
| **Riley** (Manager / Auditor) | **Team** | Tabs **Skill matrix**, **Development**, **Budgets**, **Audit packs**; download Kim's audit pack → the export appears in Morgan's audit log |
| **Morgan** (Tenant Admin) | **Team**, **Organisation** | See below |
| **Alex** (Platform Admin, personal workspace) | **Platform**, no Team | See below |

Morgan, **Organisation**:
- [ ] **Members**: change Lee to Manager → Lee now sees **Team**. Try to demote yourself while the only Tenant Admin → refused with a message.
- [ ] **Cost centers**: add one → **Save cost center**; **Remove** → its members become unassigned.
- [ ] **Sign-in & invites**: **Add domain** adds a row marked *waiting for approval*; **Invite** adds a row; removing works.
- [ ] **Remove a member** → choose Kim → Kim disappears from the list. Then, as Kim, **Reset demo data** in the sidebar puts Kim back.
- [ ] **Currency**: change to USD → **Save currency** → Kim's totals now in USD.
- [ ] **Learning sources**: add *Kestrel Labs training* → it shows for Kim and Lee in their roadmap picker; remove it → it is deleted (unused). Lee's AZ-500 course uses Kestrel Academy, so removing that one archives it and Lee still sees it on the course.
- [ ] **Audit log**: every change above is listed with who and when; there is no edit or delete control.

Alex, **Platform**:
- [ ] Workspace list includes Kestrel Labs and personal workspaces.
- [ ] **Email domains**: Morgan's new domain is listed as waiting → **Approve** → Morgan sees it as active. **Withdraw** removes it.
- [ ] **Create organisation** with name, short id, currency, optional email domain and issuer → listed; a duplicate short id → error message.
- [ ] **Platform learning sources** section: add one → it appears on the roadmap picker for Kim. Kim cannot open this page ("needs the Platform Admin role").

## 8. Container stack: sign-in

With the mock provider (README, container section step 2):
- [ ] https://localhost:8443 → **Sign in** → the mock's page at `oidc.localhost:8090`.
- [ ] Claims `{"email": "pat1@kestrel.example", "email_verified": true}` → back in LearnTrack, member of Kestrel Labs, no wizard.
- [ ] Sign out → back to the sign-in screen; the browser back button doesn't show data.
- [ ] Claims `{"email": "x1@example.test"}` → a personal workspace and the first-run wizard.
- [ ] Entra-like claims: see [ENTRA.md, section 7b](ENTRA.md#7-test-xms_edov).

Without any sign-in configured (`OIDC_*` empty, `LEARNTRACK_DEV_LOGIN=false`):
- [ ] The page shows "Sign-in isn't configured yet", not an error.

With Microsoft Entra ID: [ENTRA.md, steps 6 and 7c](ENTRA.md#6-check-it).

## 9. Container stack: operations

- [ ] http://localhost:8081 → redirected to https://localhost:8443.
- [ ] `docker compose -f deploy/docker-compose.yml ps -a` → all `Up`, `db-migrator` `Exited (0)`.
- [ ] `docker compose -f deploy/docker-compose.yml exec db-backup backup.sh incr` → "done: …tar.age".
- [ ] Restore with the README command into a fresh volume → "restored into /restore/data".

## When something fails

Note the section and step, the demo user, the mode (mock, API, stack), and a screenshot. For the stack, add `docker compose -f deploy/docker-compose.yml logs --tail 50 backend-api streamlit-ui`.
