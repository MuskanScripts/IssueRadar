# Start everything: the Radar dashboard and the login website, each in its own window.
#
#   powershell -ExecutionPolicy Bypass -File .\run-all.ps1
#
# Leave both windows open while you use FirstPR. Closing a window stops that app.
#   Radar          http://127.0.0.1:8765
#   Login website  http://localhost:8090
$root = $PSScriptRoot
$wslRoot = "/mnt/c" + ($root.Substring(2) -replace '\\', '/')

# Opens a new PowerShell window running $script. Encoded, so no quoting can break it.
function Open-Window([string]$script) {
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($script))
    Start-Process powershell -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-EncodedCommand", $encoded
}

# 1. Free memory: stop another project's containers that start together with WSL.
Write-Host "Stopping other Docker containers to free memory..."
wsl -e docker stop airflow grafana prometheus pipeline-exporter dashboard dbt streaming 2>$null | Out-Null

# 2. Login website (Docker in WSL).
Open-Window @"
`$host.UI.RawUI.WindowTitle = 'FirstPR login website (port 8090)'
Write-Host 'FirstPR login website: http://localhost:8090  (keep this window open)' -ForegroundColor Green
wsl --cd '$wslRoot' -e docker compose -f infra/compose/compose.yaml -f infra/compose/compose.local.yaml up
"@

# 3. Radar dashboard.
Open-Window @"
`$host.UI.RawUI.WindowTitle = 'FirstPR Radar (port 8765)'
Write-Host 'FirstPR Radar: http://127.0.0.1:8765  (keep this window open; first page load takes about a minute)' -ForegroundColor Green
Set-Location '$root'
& '.\start.ps1'
"@

Write-Host ""
Write-Host "Two windows opened. In about a minute open:" -ForegroundColor Green
Write-Host "  Radar          http://127.0.0.1:8765"
Write-Host "  Login website  http://localhost:8090"
