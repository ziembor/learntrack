# Synchronising the deployment with the code

How the LearnTrack deployment on `straylight.ehlo.pl` is brought in line with a commit of this repository, and how
its settings (Platform Admins, sign-in) are changed. The server side is documented in the Stalwart deploy guide,
section 12.5 (`docs/deploy/README.md` in the `stalwart-aio` repository); this file covers the LearnTrack part.

## What runs where

| Piece | Where |
|---|---|
| Source checkout used to build images | `/opt/learntrack` (git clone of `github.com/ziembor/learntrack`, detached HEAD) |
| Build and restart script | `/opt/stalwart-deploy/scripts/learntrack-build.sh` (copy of `stalwart-aio`'s script) |
| Images | `localhost/learntrack-app:{<commit>,local}`, `localhost/learntrack-backup:{<commit>,local}` |
| Services | Podman quadlet units `learntrack-*` (`systemctl status learntrack-api`, etc.) |
| Settings file (no passwords) | `/etc/stalwart-deploy/learntrack.env` |
| Passwords and keys | Podman secrets `learntrack_*` (never print them) |
| Database | `learntrack-db` (PostgreSQL), reached through `learntrack-pgbouncer` |
| Backups | `learntrack-backup` writes to the volume `learntrack-backups`; copy them off the host |

The API reads `LEARNTRACK_PLATFORM_ADMINS` from `learntrack.env` at start. Platform Admin is **not** stored in the
database and not set from the UI (see README, *Organisations and roles*). The database column `users.is_platform_admin` is unused.

## Synchronising the code

The deployment runs a commit that is pinned explicitly. Move it to a newer commit as follows.

1. **Choose the version.** Normally the tag of the newest [release](https://github.com/ziembor/learntrack/releases), for example `v0.4.0`;
   use it wherever `<commit>` stands below. Between releases, take the tip of `origin/main`.
   ```bash
   git -C /root/repos/learntrack fetch origin --prune
   git -C /root/repos/learntrack log --oneline -1 origin/main
   ```
   The commit must be on GitHub: the build clones from there, not from the local checkout.
2. **Read what changes.** Read *Upgrading* in the release notes (`docs/ChangeLogs`). Without a release, look for new migrations (`backend/migrations/versions/`) and new settings.
   ```bash
   git -C /opt/learntrack log --oneline <current>..<new>
   ```
3. **Take a backup.** This is required before any restart, because the restart runs migrations.
   ```bash
   podman exec learntrack-backup backup.sh incr
   ```
   Confirm the new file appears under `/backups/chain-*`. Copy the backup off the host (see *Backups* in the guide).
4. **Build and restart.**
   ```bash
   cd /opt/stalwart-deploy && LEARNTRACK_REF=<commit> scripts/learntrack-build.sh
   ```
   The script fetches `/opt/learntrack`, checks out the commit, builds both images, and if `learntrack-api` is
   running it restarts `learntrack-migrate` (runs `backend.ops.migrate`) and then the UI, API, worker, scheduler and
   backup services. Save its output in a log file.
5. **Record the commit.** Change the default `REF=` in `scripts/learntrack-build.sh` (in `stalwart-aio`) to the new
   commit, so a later run without `LEARNTRACK_REF` builds the same code.
6. **Verify** (see *Checks* below).

If the new build misbehaves, run step 4 again with the previous commit. The database migrations are not reversed
automatically; restore from the backup if a migration must be undone.

## Changing Platform Admins

`LEARNTRACK_PLATFORM_ADMINS` is a comma-separated list of verified mail addresses.

1. Edit `/etc/stalwart-deploy/learntrack.env` and keep the existing addresses:
   ```
   LEARNTRACK_PLATFORM_ADMINS=zbadm@ehlo.pl,learntrack@ehlo.pl
   ```
   Keep a copy of the file before editing.
2. Restart the API so it reads the file:
   ```bash
   systemctl restart learntrack-api
   ```
3. The person signs in once through Stalwart. The **Platform** entry appears in the navigation. The check uses the
   address Stalwart reports as verified (`email_verified: true`), and is repeated on every request, so removing an
   address takes effect at its next request after the restart.

A Platform Admin must have a mailbox on the identity provider. Addresses that are not in Stalwart cannot sign in.

## Checks

```bash
podman ps --format '{{.Names}} {{.Status}}' | grep learntrack
systemctl is-active learntrack-migrate learntrack-api learntrack-ui
podman exec learntrack-db psql -U migrator_admin -d learntrack -c 'select version_num from alembic_version;'
curl -sS https://learntrack.ehlo.pl/auth/config    # "oidc":true, "dev_login":false, issuer https://straylight.ehlo.pl
journalctl -u learntrack-api --since '-10min' | grep -iE 'error|traceback' || echo 'no errors'
```

After a code update, `alembic_version` must equal the head revision of `backend/migrations/versions/`
(for the commit `0cf1401` it is `0006`). After a Platform Admin change, sign in as that person and confirm the
**Platform** page appears.

## Things to avoid

- Do not print the contents of `/etc/stalwart-deploy/learntrack.env` together with secrets, and never print Podman
  secrets. The env file itself has no passwords.
- Do not run `learntrack-secrets.sh --rotate-client` as part of a routine update: it changes the OAuth client secret
  and requires an API restart.
- Do not set `LEARNTRACK_DEV_LOGIN=true` on the server. It lets anyone act as a demo user without signing in.
- Do not edit the database by hand to change roles or memberships. Use the app, or the migrations.
