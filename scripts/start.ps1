param(
    [string]$BindHost = '127.0.0.1',
    [int]$Port = 8000
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$venvDir = Join-Path $root '.venv'
$python = Join-Path $venvDir 'Scripts\python.exe'
$backend = Join-Path $root 'backend'

Write-Host "Balaji Biryani → starting server on http://$BindHost`:$Port" -ForegroundColor Cyan

if (-not (Test-Path $python)) {
    Write-Host 'Creating Python 3.11 virtual environment…' -ForegroundColor Yellow
    py -3.11 -m venv $venvDir
}

$requirements = Join-Path $backend 'requirements.txt'
if (Test-Path $requirements) {
    & $python -m pip install --disable-pip-version-check -q -r $requirements
} else {
    & $python -m pip install --disable-pip-version-check -q fastapi uvicorn sqlalchemy pydantic alembic PyJWT bcrypt pytest httpx pyotp jinja2 python-multipart qrcode
}

Push-Location $backend
try {
    Write-Host 'Preparing database and demo data…' -ForegroundColor Yellow
    & $python -m app.seed
    if ($LASTEXITCODE -ne 0) { throw 'Seeding failed. Check the output above.' }

    Write-Host 'Admin panel: http://127.0.0.1:'$Port'/admin' -ForegroundColor Green
    Write-Host 'API docs:    http://127.0.0.1:'$Port'/docs' -ForegroundColor Green
    Write-Host 'Press Ctrl+C to stop.' -ForegroundColor DarkGray
    & $python -m uvicorn app.main:app --host $BindHost --port $Port
}
finally {
    Pop-Location
}
