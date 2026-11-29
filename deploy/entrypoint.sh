#!/bin/sh
set -e

# Demo data is opt-in. Production should keep SEED_DEMO=0 and use real accounts.
if [ "${SEED_DEMO:-0}" = "1" ]; then
  echo "Seeding demo data (SEED_DEMO=1)..."
  python -m app.seed
fi

exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
