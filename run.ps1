# Start IGRUS.  -Background: tray only.  -Quit: close the running instance.
param([switch]$Background, [switch]$Quit)

$pythonw = Join-Path $env:LOCALAPPDATA "IGRUS\venv\Scripts\pythonw.exe"
if (-not (Test-Path $pythonw)) { Write-Error "Run setup.ps1 first."; exit 1 }

$arguments = @("`"$(Join-Path $PSScriptRoot 'igrus_launcher.pyw')`"")
if ($Background) { $arguments += "--background" }
if ($Quit) { $arguments += "--quit" }
Start-Process -FilePath $pythonw -ArgumentList $arguments
