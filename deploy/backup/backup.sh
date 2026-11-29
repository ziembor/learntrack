#!/bin/sh
# db-backup (ADR-19): encrypted full + block-level incremental backups of the whole cluster.
#
#   backup.sh loop   take a backup now, then every BACKUP_INTERVAL_SECONDS (default: daily)
#   backup.sh full   take a full backup (starts a new chain)
#   backup.sh incr   take an incremental on top of the current chain (full if there is none)
#
# Layout under /backups:
#   CURRENT                      name of the chain the next incremental extends
#   chain-<UTC>/NNN-<kind>.tar.age   the backup, tar'ed and encrypted to BACKUP_AGE_RECIPIENT
#   chain-<UTC>/NNN-<kind>.manifest  its backup_manifest, in clear: the next --incremental needs it
# The container only holds the age *public* key: it can write backups but never read them back.
set -eu

ROOT=/backups
: "${BACKUP_AGE_RECIPIENT:?set BACKUP_AGE_RECIPIENT (an age public key)}"
: "${PGHOST:?}" "${PGUSER:?}"
FULL_EVERY=${BACKUP_FULL_EVERY:-7}            # backups per chain (1 full + N-1 incrementals)
INTERVAL=${BACKUP_INTERVAL_SECONDS:-86400}
KEEP_CHAINS=${BACKUP_KEEP_CHAINS:-2}

log() { echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $*"; }

take() {
  mode=$1
  chain=$(cat "$ROOT/CURRENT" 2>/dev/null || true)
  last=""
  if [ -n "$chain" ] && [ -d "$ROOT/$chain" ]; then
    last=$(ls "$ROOT/$chain"/*.manifest 2>/dev/null | sort | tail -n 1 || true)
  fi
  count=0
  [ -n "$last" ] && count=$(ls "$ROOT/$chain"/*.manifest | wc -l)
  if [ "$mode" = full ] || [ -z "$last" ] || [ "$count" -ge "$FULL_EVERY" ]; then
    chain="chain-$(date -u +%Y%m%dT%H%M%SZ)"
    mkdir -p "$ROOT/$chain"
    kind=full
    count=0
    set --
  else
    kind=incr
    set -- "--incremental=$last"
  fi
  seq=$(printf '%03d' $((count + 1)))
  work="$ROOT/.work-$chain-$seq"
  rm -rf "$work"
  # Never leave an unencrypted copy of the cluster behind, whatever happens below.
  trap 'rm -rf "$work" "$ROOT/$chain/$seq-$kind".*.tmp' EXIT INT TERM
  log "taking $kind backup $chain/$seq"
  pg_basebackup --pgdata="$work" --format=plain --wal-method=stream --checkpoint=fast \
    --no-password --label="learntrack $chain/$seq $kind" "$@"
  cp "$work/backup_manifest" "$ROOT/$chain/$seq-$kind.manifest.tmp"
  tar -C "$work" -cf - . | age --encrypt --recipient "$BACKUP_AGE_RECIPIENT" \
    > "$ROOT/$chain/$seq-$kind.tar.age.tmp"
  # The manifest is published last: an interrupted run never becomes the base of an incremental.
  mv "$ROOT/$chain/$seq-$kind.tar.age.tmp" "$ROOT/$chain/$seq-$kind.tar.age"
  mv "$ROOT/$chain/$seq-$kind.manifest.tmp" "$ROOT/$chain/$seq-$kind.manifest"
  rm -rf "$work"
  trap - EXIT INT TERM
  echo "$chain" > "$ROOT/CURRENT"
  log "done: $chain/$seq-$kind.tar.age ($(du -h "$ROOT/$chain/$seq-$kind.tar.age" | cut -f1))"
  prune
}

prune() {
  ls -d "$ROOT"/chain-* 2>/dev/null | sort -r | tail -n +"$((KEEP_CHAINS + 1))" | while read -r old; do
    log "removing old chain $(basename "$old")"
    rm -rf "$old"
  done
}

# One backup at a time (the loop and a manual `backup.sh full` may overlap). Inside the lock, leftovers
# of a run that was killed (power loss, OOM) are removed first: they are unencrypted.
locked() {
  exec 9>"$ROOT/.lock"
  flock -n 9 || { log "another backup is running"; exit 1; }
  rm -rf "$ROOT"/.work-* "$ROOT"/chain-*/*.tmp
  for d in "$ROOT"/chain-*; do   # a chain without a published manifest: an interrupted first full
    if [ -d "$d" ] && ! ls "$d"/*.manifest >/dev/null 2>&1; then rm -rf "$d"; fi
  done
}

case "${1:-loop}" in
  full) locked; take full ;;
  incr) locked; take incr ;;
  loop)
    while true; do
      # Each run is its own process: `set -e` does not apply inside the left side of `||`.
      "$0" incr || log "backup FAILED (will retry next interval)"
      sleep "$INTERVAL"
    done ;;
  *) echo "usage: backup.sh loop|full|incr" >&2; exit 2 ;;
esac
