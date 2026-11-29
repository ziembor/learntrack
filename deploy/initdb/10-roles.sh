#!/bin/sh
# Runs once, when postgres-db initialises an empty volume (ADR-19). POSTGRES_USER (migrator_admin)
# owns the database; this adds the two other roles and lets the backup role replicate.
set -eu
: "${APP_DB_PASSWORD:?}" "${BACKUP_DB_PASSWORD:?}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
     -v app_pw="$APP_DB_PASSWORD" -v backup_pw="$BACKUP_DB_PASSWORD" <<'SQL'
CREATE ROLE app_user LOGIN PASSWORD :'app_pw';
CREATE ROLE backup_replicator LOGIN REPLICATION PASSWORD :'backup_pw';
-- Nobody but the owner creates objects in public.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
SQL

# The image's catch-all "host all all all" line does not cover replication connections.
echo "host replication backup_replicator all scram-sha-256" >> "$PGDATA/pg_hba.conf"
