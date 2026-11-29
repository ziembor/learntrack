# ADR-05: Clickable Streamlit mock behind a repository interface

| Field | Value |
|---|---|
| Status | Accepted |
| Date | 2026-11-29 |
| Deciders | Project owner (answered a planning question) |
| Related | ADR-03, ADR-08, ADR-11, ADR-13; NFR-4 |

## Context
The UX-first direction (ADR-03) still needs a decision on how much of the stack sits under the first screens.

## Discussion
- **Question asked:** "How much of the 9-container infrastructure should come with the first UX slice?"
- **Options:**
  - **Thin working stack** (Claude recommended this). Streamlit, FastAPI and one Postgres, with a dev-login stub and seed data.
  - **Clickable mock first.** Streamlit pages backed by fixtures, with no backend. This is the fastest way to check the screens, but more of it is thrown away later.
  - **Full stack from day one.** All 9 containers and real OIDC come before the screens are polished.
- **Outcome:** the project owner chose the **clickable mock first**, not the recommendation.
- **Mitigation agreed in the plan:** to reduce throwaway, pages talk only to a `Repository` protocol. The business rules live in `backend/domain/` (ADR-08) and are reused by the real API.

## Decision
M1 is a Streamlit app whose pages call `app_ui/data/repository.py::Repository`. `get_repo()` returns `MockRepository` (fixtures in session state) when `LEARNTRACK_DATA=mock`, which is the default. Phase 2 adds an HTTP implementation behind the same protocol.

## Consequences
- Positive: no database or containers are needed to review the UX. Iteration is quick, and the domain rules are already real and tested.
- Negative: data does not persist beyond the session (an "Export my data" JSON download is provided). The NFR-4 rule that Streamlit is presentation-only does not hold yet: the mock imports the domain layer directly.
- Changes ADR-01? No. This is the approach ADR-01 describes.
