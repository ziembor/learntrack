# ADR-27: A version tag publishes a GitHub release

| Field | Value |
|---|---|
| Status | Accepted |
| Date | 2026-12-24 |
| Deciders | Project owner, main working session |
| Related | ADR-14 (git and the assistant); ADR-19 (containers); ADR-25 (CI) |

## Context
LearnTrack had no tags or releases, and the version was stated in two places with different numbers. The server builds its images from a chosen commit, so nothing told people what a deployment contains or what to do before an upgrade.

## Discussion
- **Question raised:** is a GitHub release reasonable, and in what form? Raised by the project owner.
  - **Options considered:** a tag with release notes; the same plus ready-made images in the GitHub registry; a Python package or installer; automatic deployment.
  - **Outcome:** the working session first proposed ready-made images. It then found that the server already builds from a commit or a tag, and recommended the tag with notes only. The project owner accepted that.
- **Question raised:** where does the version come from?
  - **Outcome:** the project owner asked for one source of truth. It is `version` in `pyproject.toml`.
- **Question raised:** where are changes described?
  - **Outcome:** the project owner asked for changelogs in `docs/ChangeLogs`, with a separate file for every big version. Release notes are taken from there.
- **Question raised:** may a change with failing tests be merged?
  - **Outcome:** no. The project owner accepted that the CI check becomes required on `main`.

## Decision
Pushing a tag `v<version>` runs the CI checks and then publishes a GitHub release with that version's changelog section. The tag must be on `main`, match `pyproject.toml`, and have a dated changelog section; otherwise nothing is published. Deployment stays a separate, manual step.

## Consequences
- Positive: a deployment can be named by version, and its upgrade steps are on the release page.
- Negative / trade-offs: the server still builds the images, so it needs the source and the time to build. A wrong tag has to be deleted and pushed again.

## Follow-ups
- Consider images in the GitHub registry when building on the server becomes a problem.
