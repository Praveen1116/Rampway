#!/bin/sh
set -e

DB_PATH="${SQLITE_PATH:-./backend/rampway.db}"
DB_DIR="$(dirname "$DB_PATH")"
mkdir -p "$DB_DIR"

if [ ! -f "$DB_PATH" ]; then
  echo "[rampway] SQLite DB not found at $DB_PATH — initializing and seeding..."
  python -c "from backend.db import init_db; init_db()"
  python -m backend.seed
else
  echo "[rampway] Using existing SQLite DB at $DB_PATH"
fi

exec uvicorn backend.main:app --host 0.0.0.0 --port "${PORT:-8000}"

