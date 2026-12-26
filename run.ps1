# Build the frontend, then serve the console with the sample runs at http://127.0.0.1:8000
# Needs uv and Node 22. Extra arguments go to `review-console serve`, for example --port 9000.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
Push-Location frontend
try {
    npm ci --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    npm run build
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally { Pop-Location }
New-Item -ItemType Directory -Force data | Out-Null
uv run --project backend review-console serve --db data/console.sqlite --fixtures tests/fixtures/runs --static frontend/dist @args
exit $LASTEXITCODE
