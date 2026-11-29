#!/bin/sh
# Rebuild a data directory from one backup chain (ADR-19):
#   restore.sh <chain dir> <age identity file> <empty output dir> [last sequence number, e.g. 003]
# Decrypts each backup of the chain in order (up to the given one) and merges them with pg_combinebackup.
# Start PostgreSQL 19 on the output dir. UNLOGGED tables (sign-in sessions) come back empty.
set -eu
chain=${1:?chain dir}; identity=${2:?age identity file}; out=${3:?output dir}; upto=${4:-999}
work=$(mktemp -d "${TMPDIR:-/tmp}/restore.XXXXXX")
trap 'rm -rf "$work"' EXIT
dirs=""
# Only backups whose manifest was published are complete (backup.sh writes the manifest last).
for m in $(ls "$chain"/*.manifest | sort); do
  f="${m%.manifest}.tar.age"
  [ -f "$f" ] || { echo "missing $(basename "$f")" >&2; exit 1; }
  seq=$(basename "$f" | cut -c1-3)
  [ "$seq" -gt "$upto" ] && break
  d="$work/$seq"
  mkdir -p "$d"
  age --decrypt --identity "$identity" "$f" | tar -C "$d" -xf -
  dirs="$dirs $d"
  echo "decrypted $(basename "$f")"
done
[ -n "$dirs" ] || { echo "no backups in $chain" >&2; exit 1; }
# shellcheck disable=SC2086
pg_combinebackup --output="$out" $dirs
echo "restored into $out"
