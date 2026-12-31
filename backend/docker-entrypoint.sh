#!/bin/sh
# FINANCE_MODE picks the database (each docker-compose file sets it):
#   real    -> /app/database/finance.db, bind-mounted from ./database (docker-compose.yml)
#   sandbox -> Plaid sandbox with an empty throwaway database in /demo (docker-compose.sandbox.yml)
#   demo    -> invented demo data seeded into /demo; no Plaid
# /demo is a tmpfs, so sandbox and demo data disappear when the container stops.
# The older SANDBOX=1 / DEMO=1 switches still work when FINANCE_MODE isn't set.
set -e
MODE="${FINANCE_MODE:-}"
if [ -z "$MODE" ]; then
  if [ "$SANDBOX" = "1" ]; then MODE=sandbox; elif [ "$DEMO" = "1" ]; then MODE=demo; else MODE=real; fi
fi

case "$MODE" in
  sandbox)
    export FINANCE_DB=/demo/sandbox.db PLAID_ENV=sandbox
    echo "SANDBOX mode: Plaid sandbox, ephemeral database at $FINANCE_DB"
    ;;
  demo)
    export FINANCE_DB=/demo/demo.db
    unset PLAID_CLIENT_ID PLAID_SECRET PLAID_SANDBOX_SECRET
    echo "DEMO mode: seeding ephemeral database at $FINANCE_DB"
    python scripts/seed_demo.py --db "$FINANCE_DB" --files /demo/files
    ;;
  real)
    # Without the bind mount, your data would be written inside the container and lost.
    if ! grep -qs " /app/database " /proc/mounts; then
      echo "Refusing to start: real mode needs ./database mounted at /app/database (use docker-compose.yml)" >&2
      exit 1
    fi
    ;;
  *)
    echo "Unknown FINANCE_MODE: $MODE (use real, sandbox or demo)" >&2
    exit 1
    ;;
esac
exec gunicorn --workers 1 --threads 4 --bind 0.0.0.0:5055 app:app
