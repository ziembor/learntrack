# Security policy

## Supported versions

Only the latest commit on `main` gets security fixes. Update to it before you report a problem.

## Report a vulnerability

**Do not open a public issue or pull request for a vulnerability.**

1. If the repository's **Security** tab shows **Report a vulnerability**, use it. Only the maintainers see the report.
2. Otherwise, contact the maintainer, [ziembor](https://github.com/ziembor), privately. Say only that you have a security report, and agree on a private channel before you send details.

Please include:

- what an attacker can do, and which role they need (none, Learner, Manager / Auditor, Tenant Admin, Platform Admin);
- the steps to reproduce it, using demo data;
- the commit, and how you run LearnTrack (demo data, API mode or the container stack).

Never include real passwords, session ids, tokens, transcripts or evidence files.

## What happens next

The maintainer confirms the problem, fixes it on `main` and tells you when the fix is available. This is a small project, so there is no guaranteed response time and no bug bounty. Please give the maintainer a reasonable time to fix the problem before you publish it. You are credited if you wish.

## Scope

Reports about these are especially welcome:

- reading or changing the data of another user or organisation;
- getting a higher role, or joining an organisation without an invite or an approved email domain;
- sign-in, sessions and the encryption of stored tokens;
- evidence uploads and downloads, audit packs and imports;
- changing or deleting entries in the audit log.

Not in scope:

- the demo sign-in (`X-Dev-User`), which has no password by design and must stay off outside development;
- problems that need access to the server, the database or the operator's secrets;
- vulnerabilities in a dependency that LearnTrack does not reach. Report those to the dependency's own project.

## Testing

Test only on your own installation, with demo data. Do not test on someone else's, and do not run load or denial-of-service tests against it.
