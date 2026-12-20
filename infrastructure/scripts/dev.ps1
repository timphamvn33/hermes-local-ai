# Start the full local dev stack: Hermes gateway (API server), FastAPI backend, Vite UI.
# Usage:  powershell -ExecutionPolicy Bypass -File infrastructure\scripts\dev.ps1
# Stop:   close the opened windows (or Ctrl+C in each).
$ErrorActionPreference = "Stop"
$root = Resolve-Path "$PSScriptRoot\..\.."
$hermes = Join-Path $env:LOCALAPPDATA "hermes\bin\hermes.exe"
$py = Join-Path $root ".venv\Scripts\python.exe"

function Test-Up($url) {
    try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 $url | Out-Null; return $true } catch { return $false }
}

if (-not (Test-Path $py)) {
    Write-Host "Creating .venv and installing backend deps..."
    & py -3.13 -m venv (Join-Path $root ".venv")
    & $py -m pip install -q "fastapi>=0.115" "uvicorn>=0.30" "httpx>=0.27" "python-multipart>=0.0.9" "pyyaml>=6" `
        "numpy>=2" "fastembed>=0.5" "pypdf>=5" "pytest>=8" "pytest-asyncio>=0.24"
}
if (-not (Test-Path (Join-Path $root "apps\desktop\node_modules"))) {
    Push-Location (Join-Path $root "apps\desktop"); npm install --no-audit --no-fund; Pop-Location
}

if (Test-Up "http://127.0.0.1:8642/v1/health") {
    Write-Host "Hermes gateway already running."
} else {
    Write-Host "Starting Hermes gateway (API server on :8642)..."
    Start-Process -FilePath $hermes -ArgumentList "gateway", "run" -WindowStyle Minimized
}

if (-not (Test-Up "http://127.0.0.1:8765/api/health")) {
    Write-Host "Starting backend on :8765..."
    Start-Process -FilePath $py -ArgumentList "-m", "app.main" -WorkingDirectory (Join-Path $root "apps\backend") -WindowStyle Minimized
}

Write-Host "Starting UI on http://localhost:5173 ..."
Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "npm run dev" -WorkingDirectory (Join-Path $root "apps\desktop") -WindowStyle Minimized
Start-Sleep -Seconds 3
Start-Process "http://localhost:5173"
