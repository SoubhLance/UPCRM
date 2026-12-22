# Starts the UPCRM backend and frontend, then opens the browser.
# Double-click dev.cmd, or run:  .\dev.ps1
# To stop: close the two windows it opens.

$ErrorActionPreference = "Stop"
$root     = $PSScriptRoot
$python   = Join-Path $root "venv\python.exe"
$backend  = Join-Path $root "backend"
$frontend = Join-Path $root "frontend\frontend"
$apiUrl   = "http://127.0.0.1:8000"
$appUrl   = "http://localhost:5173"

function Stop-WithMessage($text) {
    Write-Host "STOPPED: $text" -ForegroundColor Red
    exit 1
}

function Test-Url($url) {
    try {
        Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 2 | Out-Null
        return $true
    } catch {
        return $false
    }
}

function Wait-ForUrl($name, $url, $seconds) {
    Write-Host "Waiting for the $name..." -NoNewline
    $deadline = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-Url $url) {
            Write-Host " ready" -ForegroundColor Green
            return
        }
        Write-Host "." -NoNewline
        Start-Sleep -Seconds 1
    }
    Write-Host ""
    Stop-WithMessage "the $name did not start. Look for the error in its window."
}

# Opens a new window that stays open, so you can read the logs and errors
function Start-Window($folder, $title, $command) {
    $full = "`$Host.UI.RawUI.WindowTitle = '$title'; $command"
    Start-Process powershell.exe -WorkingDirectory $folder -ArgumentList "-NoProfile", "-NoExit", "-Command", $full
}

# --- Checks ---
if (-not (Test-Path $python)) { Stop-WithMessage "venv\python.exe was not found." }
if (-not (Test-Path (Join-Path $backend ".env"))) {
    Stop-WithMessage "backend\.env is missing. Copy .env.example to .env and fill it in."
}
if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) { Stop-WithMessage "npm was not found. Install Node.js." }
if (-not (Test-Path (Join-Path $frontend "node_modules"))) {
    Write-Host "Installing frontend packages (first time only)..."
    Push-Location $frontend
    npm.cmd install
    $code = $LASTEXITCODE
    Pop-Location
    if ($code -ne 0) { Stop-WithMessage "npm install failed." }
}

# --- Backend ---
if (Test-Url $apiUrl) {
    Write-Host "Backend is already running"
} else {
    Start-Window $backend "UPCRM backend" "& '$python' -m uvicorn main:app --reload"
    Wait-ForUrl "backend" $apiUrl 60
}

# --- Frontend ---
# strictPort: fail instead of moving to another port, because the backend only allows 5173
if (Test-Url $appUrl) {
    Write-Host "Frontend is already running"
} else {
    Start-Window $frontend "UPCRM frontend" "npm.cmd run dev -- --port 5173 --strictPort"
    Wait-ForUrl "frontend" $appUrl 60
}

Start-Process $appUrl
Write-Host "UPCRM is running at $appUrl" -ForegroundColor Green
Write-Host "To stop it, close the backend and frontend windows."
