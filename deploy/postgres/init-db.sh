#!/bin/sh
# Create the Psikopedi roles and databases. Run once against a fresh server
# as a superuser; the postgres Docker image runs it from
# /docker-entrypoint-initdb.d, CI runs it against its service container.
#
#   psikopedi_migrator  owns the databases and their schema; the only role
#                       that can change the schema (Alembic).
#   psikopedi_app       used by the web process; reads and writes rows in
#                       existing tables, nothing more.
#
# Environment:
#   MIGRATOR_PASSWORD, APP_DB_PASSWORD   required
#   PSIKOPEDI_DATABASES                  space-separated, default "psikopedi"
#   PGHOST/PGUSER/PGPASSWORD/...         standard libpq variables, if not local
set -eu

: "${MIGRATOR_PASSWORD:?MIGRATOR_PASSWORD is required}"
: "${APP_DB_PASSWORD:?APP_DB_PASSWORD is required}"
DATABASES="${PSIKOPEDI_DATABASES:-psikopedi}"

run() {
    psql -v ON_ERROR_STOP=1 --no-psqlrc --quiet "$@"
}

run -d postgres \
    -v migrator_password="$MIGRATOR_PASSWORD" \
    -v app_password="$APP_DB_PASSWORD" <<'SQL'
CREATE ROLE psikopedi_migrator LOGIN PASSWORD :'migrator_password';
CREATE ROLE psikopedi_app LOGIN PASSWORD :'app_password';
SQL

for db in $DATABASES; do
    run -d postgres -v db="$db" <<'SQL'
SELECT format('CREATE DATABASE %I OWNER psikopedi_migrator', :'db') \gexec
SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC', :'db') \gexec
SELECT format('GRANT CONNECT, TEMPORARY ON DATABASE %I TO psikopedi_app', :'db') \gexec
SQL

    run -d "$db" <<'SQL'
ALTER SCHEMA public OWNER TO psikopedi_migrator;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO psikopedi_app;
ALTER DEFAULT PRIVILEGES FOR ROLE psikopedi_migrator IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO psikopedi_app;
ALTER DEFAULT PRIVILEGES FOR ROLE psikopedi_migrator IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO psikopedi_app;
SQL
    echo "init-db: created database $db"
done
