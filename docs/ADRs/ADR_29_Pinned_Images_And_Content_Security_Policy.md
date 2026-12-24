# ADR-29: Pinned container images and a Content-Security-Policy

| Field | Value |
|---|---|
| Status | Accepted |
| Date | 2026-12-24 |
| Deciders | Project owner, main working session |
| Related | ADR-19 (container stack); ADR-28 (the same security review) |

## Context
The review against the OWASP Top 10 found that the browser got no Content-Security-Policy, that the stack ran Traefik 3.3 with 76 known advisories, and that images were named only by tags, whose content can change.

## Discussion
- **Question raised:** should these three points be fixed?
  - **Outcome:** the project owner asked for all three after release 0.4.1.
- **Technical points:** chosen by the working session; the project owner has not discussed them one by one.
  - Traefik 3.8.3 and 3.7.23 both had no known advisories on 2026-12-24. The stack uses the newer one.
  - Images keep their readable tag and get a digest. The digest covers all processor types.
  - Scripts may come only from LearnTrack itself. Streamlit's one inline script is allowed by its hash, not by `unsafe-inline`, and `unsafe-eval` was not needed on any page.
  - Styles need `unsafe-inline`, because Streamlit writes them at run time.
  - Pictures from other sites are blocked. A picture in someone's text could otherwise report who opened it.

## Decision
Every image that is not built here is pinned as `tag@sha256:digest`, with the same digest everywhere. Traefik sends a Content-Security-Policy that allows LearnTrack's own files only. Tests check both.

## Consequences
- Positive: a rebuild gives the same base images, and injected scripts, pictures and requests to other sites are stopped by the browser.
- Negative / trade-offs: security updates of base images no longer arrive with a rebuild; the digests must be renewed on purpose. A Streamlit update can change the script's hash; a test fails then.

## Follow-ups
- Decide whether Dependabot should propose new digests automatically.
