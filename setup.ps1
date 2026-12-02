# Creates the IGRUS virtual environment outside the project folder and installs dependencies.
# Run:  powershell -ExecutionPolicy Bypass -File .\setup.ps1
param([switch]$Dev)

$ErrorActionPreference = "Stop"
$venv = Join-Path $env:LOCALAPPDATA "IGRUS\venv"
$python = Join-Path $venv "Scripts\python.exe"

if (-not (Test-Path $python)) {
    py -3.12 -c "import sys" 2>$null
    if ($LASTEXITCODE -ne 0) { throw "Python 3.12 is required. Install it with:  winget install Python.Python.3.12" }
    Write-Host "Creating virtual environment in $venv"
    py -3.12 -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw "Could not create the virtual environment." }
}

$requirements = if ($Dev) { "requirements-dev.txt" } else { "requirements.txt" }
# -c keeps every package at the version the tests passed with.
& $python -m pip install --disable-pip-version-check -r (Join-Path $PSScriptRoot $requirements) -c (Join-Path $PSScriptRoot "requirements.lock")
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed." }

if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
    Write-Warning "Ollama was not found. Install it with:  winget install Ollama.Ollama"
}
& (Join-Path $PSScriptRoot "make_shortcuts.ps1")
Write-Host "Setup complete. Start IGRUS with:  powershell -ExecutionPolicy Bypass -File .\run.ps1"
