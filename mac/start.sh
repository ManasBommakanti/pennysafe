#!/bin/bash
# Start Pennysafe with Docker, using your real data (docker-compose.yml), and open it in the browser.
# The Pennysafe app made by install-app.sh runs this; you can also run it from a terminal.
#
#   mac/start.sh          start (rebuilds only what changed) and open
#   mac/start.sh stop     stop the containers
set -euo pipefail

# Apps opened from Finder don't get your shell's PATH.
export PATH="/opt/homebrew/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:$PATH"
cd "$(dirname "$0")/.."
URL="http://127.0.0.1:5173"
# Always the real-data stack, whatever is set in the calling shell.
unset FINANCE_MODE SANDBOX DEMO COMPOSE_FILE COMPOSE_PROJECT_NAME

fail() {
  echo "ERROR: $1" >&2
  exit 1
}

command -v docker >/dev/null || fail "Docker isn't installed. Get Docker Desktop from https://www.docker.com/products/docker-desktop/"

if [ "${1:-}" = "stop" ]; then
  docker compose -f docker-compose.yml stop
  exit 0
fi

if ! docker info >/dev/null 2>&1; then
  echo "Starting Docker Desktop..."
  open -a Docker || fail "Docker isn't running. Start it and try again."
  for _ in $(seq 1 90); do
    docker info >/dev/null 2>&1 && break
    sleep 2
  done
  docker info >/dev/null 2>&1 || fail "Docker Desktop didn't start within 3 minutes."
fi

# The sandbox uses the same ports.
docker compose -f docker-compose.sandbox.yml down >/dev/null 2>&1 || true

echo "Starting Pennysafe..."
docker compose -f docker-compose.yml up -d --build || fail "Docker couldn't start Pennysafe."

echo "Waiting for the app..."
for _ in $(seq 1 60); do
  health=$(curl -fsS "$URL/api/health" 2>/dev/null || true)  # through the page's address, so this checks both parts
  if [ -n "$health" ]; then
    # Only open the browser if it's serving your real database.
    case "$health" in
      *'"db":"finance.db"'*|*'"db": "finance.db"'*) ;;
      *) fail "The backend isn't using finance.db ($health). Not opening the app." ;;
    esac
    open "$URL"
    echo "Ready: $URL"
    exit 0
  fi
  sleep 2
done
fail "The app didn't respond within 2 minutes. To see why, run: docker compose logs"
