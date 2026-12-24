# ADR-25: GitHub Actions runs the tests, and Ruff checks the code

| Field | Value |
|---|---|
| Status | Accepted |
| Date | 2026-12-24 |
| Deciders | Project owner, main working session |
| Related | ADR-12 (tooling; it asks for CI on Python 3.13), ADR-15 (PostgreSQL) |

## Context
Nothing ran the tests automatically, and a local run skips the PostgreSQL and sign-in tests when those services are down. An accidental deletion of the credential dialogs reached `main` this way.

## Discussion
- **Question raised:** a source review by the assistant proposed a GitHub Actions job against PostgreSQL 19, plus Ruff.
  - **Outcome:** the project owner asked to continue with the review findings.
- **Technical points:** chosen by the working session; the project owner has not discussed them one by one.
  - Ruff checks for errors and likely bugs only, not formatting, so existing code is not restyled.
  - Actions are pinned to a commit, not a tag, because a tag can be moved.

## Decision
`.github/workflows/ci.yml` runs on pull requests and on `main`, with Python 3.13, PostgreSQL 19 and the mock sign-in provider: `ruff check`, the migrations with `alembic check`, then all tests. `LEARNTRACK_REQUIRE_SERVICES=1` makes a missing service fail the run instead of skipping its tests.

## Consequences
- Positive: undefined names, model drift and untested sign-in changes stop a pull request.
- Negative / trade-offs: the repository is private, so runs use its Actions minutes. The pinned actions and images need updating by hand.

## Follow-ups
- Make the check required on `main` in the repository settings.
