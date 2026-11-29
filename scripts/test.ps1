$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
$backend = Join-Path $root 'backend'

if (-not (Test-Path $python)) { throw 'Virtual environment missing. Run .\scripts\start.ps1 first.' }

Push-Location $backend
try {
    $env:BALAJI_DATABASE_URL = 'sqlite:///' + (Join-Path $root 'backend\data\test_balajibiryani.db').Replace('\', '/')
    & $python -m pytest -q tests
    $code = $LASTEXITCODE
    Write-Host "pytest exit code: $code" -ForegroundColor $(if ($code -eq 0) { 'Green' } else { 'Red' })
    exit $code
}
finally {
    Pop-Location
}
