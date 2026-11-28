#!/bin/sh
# Restore a backup made by scripts/backup.sh into an EMPTY database.
#
#   RESTORE_DATABASE_URL   target database, connected as its owner (psikopedi_migrator)
#   AGE_IDENTITY           path to the age private key, for .age files
#
#   scripts/restore.sh backups/psikopedi-20261128T020000Z.dump.age
#
# The dump is taken with --no-owner --no-privileges: restored objects belong to
# the connecting role, and the default privileges from init-db.sh give the app
# role its row access again. Refuses to run if the target already has tables.
set -eu

file="${1:?usage: scripts/restore.sh BACKUP_FILE}"
: "${RESTORE_DATABASE_URL:?RESTORE_DATABASE_URL is required}"
url=$(printf '%s' "$RESTORE_DATABASE_URL" | sed 's|^postgresql+psycopg://|postgresql://|')

tables=$(psql "$url" -At -c "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")
if [ "$tables" != 0 ]; then
    echo "restore: target database is not empty ($tables tables); restore into a fresh database" >&2
    exit 1
fi

case "$file" in
    *.age)
        : "${AGE_IDENTITY:?AGE_IDENTITY is required for encrypted backups}"
        age -d -i "$AGE_IDENTITY" "$file" | pg_restore --no-owner --no-privileges --exit-on-error -d "$url"
        ;;
    *)
        pg_restore --no-owner --no-privileges --exit-on-error -d "$url" "$file"
        ;;
esac
echo "restore: restored $file"
psql "$url" -At -c "SELECT 'restore: schema version ' || version_num FROM alembic_version"
echo "restore: now run 'alembic upgrade head' against it; it re-locks alembic_version for the app role"
