-- Least-privilege grants for the container stack (ADR-19). Run by db-migrator as the schema owner
-- (migrator_admin) after `alembic upgrade head`. Idempotent: safe to run on every start.
--
--   migrator_admin    owns the schema; runs migrations. Never used by the running app.
--   app_user          API, worker, scheduler: data access only (no DDL), through pgbouncer.
--   backup_replicator REPLICATION only (pg_basebackup); created with that attribute by the init script.

DO $$ BEGIN EXECUTE format('GRANT CONNECT ON DATABASE %I TO app_user', current_database()); END $$;
GRANT USAGE ON SCHEMA public TO app_user;

GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_user;
-- Tables added by later migrations get the same data-only access automatically.
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO app_user;

-- The migration history is the migrator's business.
REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM app_user;

-- Audit log: append-only for the app (ADR-18). The triggers also refuse it; this is the second lock.
REVOKE UPDATE, DELETE, TRUNCATE ON audit_events FROM app_user;

-- The weekly maintenance job (ADR-17) rebuilds and vacuums these tables. MAINTAIN (PG 17+) allows
-- VACUUM / ANALYZE / REPACK without owning the table.
GRANT MAINTAIN ON background_jobs, notifications, auth_sessions, auth_pending_logins TO app_user;
