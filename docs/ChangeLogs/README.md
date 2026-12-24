# Changelogs

One file per big version (`v<major>.<minor>.md`). Small fixes to it (0.4.1, 0.4.2) go in the same file, newest first.

| Version | Date | In short |
|---|---|---|
| [0.4](v0.4.md) | 2026-12-24 | Development plan, several CPE cycles, domain approval, many fixes |
| [0.3](v0.3.md) | 2026-11-29 to 2026-12-05 | Sign-in, organisations, background jobs, container stack, learning sources, transcript import |
| [0.2](v0.2.md) | 2026-11-29 | API and PostgreSQL |
| [0.1](v0.1.md) | 2026-11-29 | Clickable prototype |

Versions 0.1 to 0.3 were never tagged or released. Their files were written afterwards from the git history, and the dates are those of the commits.

## Adding a version
1. Change `version` in `pyproject.toml` and run `uv lock`.
2. For a new big version, copy the headings of the latest file into a new one and add a row above. A test fails while the file for the current version is missing.
3. Write for the people who use and run LearnTrack: what they can do now, and what to do before upgrading. Decisions belong in the [ADRs](../ADRs/README.md); link them.

## Releasing
1. In a pull request, replace "Not released yet" with the date (`YYYY-MM-DD`), here and in the heading of the version. Merge it. Before that, renew the image digests: `docker buildx imagetools inspect <image:tag>` shows the current one, and it must be the same in every file (a test checks this).
2. Tag that commit on `main` and push the tag:
   ```bash
   git fetch origin
   git tag -a v0.4.0 -m "LearnTrack 0.4.0" origin/main
   git push origin v0.4.0
   ```
3. The **Release** workflow runs the tests and publishes the release with the notes of that version. If the tag, `pyproject.toml` and the changelog do not agree, it stops and publishes nothing.
4. Deploy the tag when you are ready: [DEPLOYMENT_SYNC.md](../DEPLOYMENT_SYNC.md).
