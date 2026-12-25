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

# Idempotent Qdrant auto-index on fresh boot (only if collection is missing or empty)
rc=0
python - <<'PY' || rc=$?
import os
import sys
import time
from backend.rag import COLLECTION_NAME, get_qdrant_client

qdrant_url = (os.getenv("QDRANT_URL") or "").strip()
max_attempts = 15 if qdrant_url else 1

for attempt in range(1, max_attempts + 1):
    try:
        client, mode = get_qdrant_client()
        exists = client.collection_exists(COLLECTION_NAME)
        count = client.count(COLLECTION_NAME, exact=True).count if exists else 0
        if not exists or count == 0:
            print(f"[rampway] Qdrant ({mode}) collection '{COLLECTION_NAME}' missing/empty (exists={exists}, count={count}) — indexing PDFs...")
            sys.exit(10)
        print(f"[rampway] Qdrant ({mode}) collection '{COLLECTION_NAME}' already has {count} points — skipping re-index.")
        sys.exit(0)
    except Exception as exc:
        if attempt < max_attempts:
            time.sleep(1)
        else:
            print(f"[rampway] WARNING: Qdrant not reachable after {max_attempts}s ({exc}); continuing startup without auto-indexing.")
            sys.exit(20)
PY

if [ "$rc" -eq 10 ]; then
  python -m backend.rag
fi

exec uvicorn backend.main:app --host 0.0.0.0 --port "${PORT:-8000}"

