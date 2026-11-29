# ADR-14: Git is read-only for the AI assistant

| Field | Value |
|---|---|
| Status | Accepted |
| Date | 2026-11-29 |
| Deciders | Project owner (standing rule in the owner's global assistant instructions) |
| Related | ADR-01 Verification section |

## Context
The work is done with an AI coding assistant (Claude Code). The owner's standing instruction is that, by default, all git actions are read-only.

## Discussion
- **Rule:** the assistant may read history, logs and earlier versions. It does not commit or push.
- **Outcome:** recorded in the plan (ADR-01, "Git stays read-only … You commit.") and here.

## Decision
The assistant does not run `git commit`, `git push` or any other command that writes history, unless the owner explicitly asks for that action. The owner reviews and commits.

## Consequences
- Positive: every change in history has passed the owner's review.
- Negative: there is a manual step for each change set.
