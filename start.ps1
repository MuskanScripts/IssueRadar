# Start FirstPR locally in one step.
#
#   .\start.ps1            # real data if FIRSTPR_GITHUB_TOKEN is set in .env, else demo data
#   .\start.ps1 -Demo      # always demo data (no token, no API calls)
#   .\start.ps1 -Port 9000
#   .\start.ps1 -Sync      # fetch fresh issues from GitHub first (takes a few minutes)
#
# First run creates .venv, installs the package and builds the dashboard.
param(
    [switch]$Demo,
    [switch]$Sync,
    [int]$Port = 8765
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$env:PYTHONIOENCODING = "utf-8"

# 1. Load .env into this process (KEY=VALUE lines; # comments and blanks ignored).
if (Test-Path .env) {
    foreach ($line in Get-Content .env) {
        if ($line -match '^\s*([A-Z0-9_]+)\s*=\s*(.*)\s*$' -and $Matches[2] -ne '') {
            Set-Item -Path "env:$($Matches[1])" -Value $Matches[2].Trim('"')
        }
    }
}

# 2. Python environment.
$firstpr = ".\.venv\Scripts\firstpr.exe"
if (-not (Test-Path $firstpr)) {
    Write-Host "Creating .venv and installing FirstPR..."
    py -3.13 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -q -e ".[dev]"
}

# 3. Config files.
if (-not (Test-Path firstpr.yaml) -or -not (Test-Path skills.yaml)) { & $firstpr init }

# 4. Dashboard build.
if (-not (Test-Path web\dist\index.html)) {
    Write-Host "Building the dashboard..."
    Push-Location web
    npm ci --no-audit --no-fund
    npm run build
    Pop-Location
}

# 5. Run.
& $firstpr doctor
if ($Demo -or -not $env:FIRSTPR_GITHUB_TOKEN) {
    if (-not $Demo) { Write-Host "No FIRSTPR_GITHUB_TOKEN in .env: starting on demo data." -ForegroundColor Yellow }
    & $firstpr serve --demo --port $Port
} else {
    $watched = (& $firstpr watch list) -join "`n"
    if ($watched -notmatch '/') {
        Write-Host "Watchlist is empty: adding the python-tooling starter pack."
        & $firstpr pack add python-tooling
        & $firstpr sync
    } elseif ($Sync) {
        & $firstpr sync
    } else {
        Write-Host "Showing the last synced data. Fresh issues: .\start.ps1 -Sync (or firstpr sync)." -ForegroundColor Yellow
    }
    Write-Host "Radar: http://127.0.0.1:$Port  (the first page load takes about a minute)" -ForegroundColor Green
    & $firstpr serve --port $Port
}
