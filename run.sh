#!/usr/bin/env bash
# Build the frontend, then serve the console with the sample runs at http://127.0.0.1:8000
# Needs uv and Node 22. Extra arguments go to `review-console serve`, for example --port 9000.
set -euo pipefail
cd "$(dirname "$0")"
(cd frontend && npm ci --no-audit --no-fund && npm run build)
mkdir -p data
exec uv run --project backend review-console serve \
  --db data/console.sqlite --fixtures tests/fixtures/runs --static frontend/dist "$@"
