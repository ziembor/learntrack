# ADR-06: PostgreSQL-only queue and blob storage (no Celery, Redis or MinIO)

| Field | Value |
|---|---|
| Status | Accepted |
| Date | 2026-11-29 |
| Deciders | Project owner (answered a planning question) |
| Related | NFR-1, req §3 container inventory; `req/code_layout.txt` |

## Context
The two source documents conflict:
- `req/learntrack_start_req.md` NFR-1: "Zero External S3 or Redis Dependencies". The queue uses `FOR UPDATE SKIP LOCKED` and `LISTEN/NOTIFY`, and evidence files are stored as BYTEA in `evidence_blobs`.
- `req/code_layout.txt`: `backend/workers/` uses **Celery tasks**, and `docker-compose.yml` lists **redis, minio**.

The directory names also differ: `app_ui/` and `backend/` against `containers/streamlit-ui` and the others.

## Discussion
- **Conflict surfaced by:** Claude, during the document review. The advisor review asked for it to be put to the owner rather than resolved silently.
- **Question asked:** "Which document wins?"
- **Options:**
  - **Requirements: PostgreSQL only** (recommended). One engine to run, back up and secure.
  - **code_layout: Celery, Redis and MinIO.** A more common stack, but it relaxes NFR-1.
- **Outcome:** requirements win, so PostgreSQL only.

## Decision
Background jobs, sessions and binary evidence all live in PostgreSQL. Celery, Redis and MinIO are dropped. `req/code_layout.txt` is to be corrected to match. The code-level layout (`app_ui/`, `backend/`, `tests/`) is kept for source code, and `containers/*` is kept for Dockerfiles in phase 6.

## Consequences
- Positive: one stateful component. Backups cover the evidence too.
- Negative: we build our own job queue (SKIP LOCKED) instead of using Celery. Large BYTEA payloads need streaming I/O and incremental backups (NFR-4).
- The M1 mock already mirrors the design: evidence metadata is separate from blobs, and blobs are deduplicated by SHA-256.

## Follow-ups
- Update `req/code_layout.txt`: remove Celery, Redis and MinIO, and describe the PG queue and BYTEA vault.
