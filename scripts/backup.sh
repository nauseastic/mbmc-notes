#!/usr/bin/env bash
# Backup DB + media/. Usage: ./scripts/backup.sh [out_dir]
# Postgres when POSTGRES_DB is set, else the local SQLite file.
set -euo pipefail
OUT="${1:-backups}"
TS="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$OUT"

if [ -n "${POSTGRES_DB:-}" ]; then
  pg_dump -h "${POSTGRES_HOST:-localhost}" -U "${POSTGRES_USER:-postgres}" \
    "$POSTGRES_DB" > "$OUT/db-$TS.sql"
else
  cp db.sqlite3 "$OUT/db-$TS.sqlite3"
fi
tar -czf "$OUT/media-$TS.tar.gz" media/ 2>/dev/null || echo "no media/ dir yet"
echo "Backup written to $OUT (db + media-$TS.tar.gz)"
