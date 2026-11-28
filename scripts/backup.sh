#!/bin/sh
# Back up the Psikopedi database: pg_dump (custom format, compressed), encrypted
# with age, written to BACKUP_DIR; old backups beyond BACKUP_KEEP_DAYS are pruned.
#
#   BACKUP_DATABASE_URL   connection as the schema owner (needs to read every table)
#   BACKUP_DIR            where to write, default ./backups
#   BACKUP_AGE_RECIPIENT  age public key (age1...). The private key is kept off the server.
#   BACKUP_KEEP_DAYS      default 30
#   BACKUP_MEDIA_DIR      if set, the uploaded images there are archived too
#
#   scripts/backup.sh               encrypted backup (requires `age`)
#   scripts/backup.sh --no-encrypt  plain dump, for local development only
#
# Restore with scripts/restore.sh. Off-site copying and scheduling are set up
# with the production server (goal H10).
set -eu

: "${BACKUP_DATABASE_URL:?BACKUP_DATABASE_URL is required}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"
KEEP_DAYS="${BACKUP_KEEP_DAYS:-30}"
ENCRYPT=1
[ "${1:-}" = "--no-encrypt" ] && ENCRYPT=0

if [ "$ENCRYPT" = 1 ]; then
    : "${BACKUP_AGE_RECIPIENT:?BACKUP_AGE_RECIPIENT is required (or pass --no-encrypt locally)}"
    command -v age >/dev/null || { echo "backup: age is not installed" >&2; exit 1; }
fi

mkdir -p "$BACKUP_DIR"
umask 077
stamp=$(date -u +%Y%m%dT%H%M%SZ)
# libpq does not understand SQLAlchemy's driver suffix.
url=$(printf '%s' "$BACKUP_DATABASE_URL" | sed 's|^postgresql+psycopg://|postgresql://|')

if [ "$ENCRYPT" = 1 ]; then
    out="$BACKUP_DIR/psikopedi-$stamp.dump.age"
    pg_dump --format=custom --compress=9 --no-owner --no-privileges "$url" | age -r "$BACKUP_AGE_RECIPIENT" > "$out.partial"
else
    out="$BACKUP_DIR/psikopedi-$stamp.dump"
    pg_dump --format=custom --compress=9 --no-owner --no-privileges "$url" > "$out.partial"
fi
# Rename only after pg_dump succeeded, so a half-written file never looks like a backup.
mv "$out.partial" "$out"
echo "backup: wrote $out ($(wc -c < "$out") bytes)"

if [ -n "${BACKUP_MEDIA_DIR:-}" ]; then
    media_out="$BACKUP_DIR/psikopedi-media-$stamp.tar.gz"
    if [ "$ENCRYPT" = 1 ]; then
        tar -C "$BACKUP_MEDIA_DIR" -czf - . | age -r "$BACKUP_AGE_RECIPIENT" > "$media_out.age.partial"
        mv "$media_out.age.partial" "$media_out.age"
        media_out="$media_out.age"
    else
        tar -C "$BACKUP_MEDIA_DIR" -czf "$media_out.partial" .
        mv "$media_out.partial" "$media_out"
    fi
    echo "backup: wrote $media_out ($(wc -c < "$media_out") bytes)"
fi

find "$BACKUP_DIR" \( -name 'psikopedi-*.dump*' -o -name 'psikopedi-media-*' \) -type f -mtime "+$KEEP_DAYS" -print -delete | sed 's/^/backup: pruned /'
