# Puts "IGRUS" on the Desktop and in the Start menu, so it can be opened after quitting.
# Ctrl+Alt+O opens it too. Delete the two shortcuts to undo.
$ErrorActionPreference = "Stop"
$pythonw = Join-Path $env:LOCALAPPDATA "IGRUS\venv\Scripts\pythonw.exe"
if (-not (Test-Path $pythonw)) { throw "Run setup.ps1 first." }

$shell = New-Object -ComObject WScript.Shell
$places = @{
    (Join-Path ([Environment]::GetFolderPath("Programs")) "IGRUS.lnk") = "CTRL+ALT+O"
    (Join-Path ([Environment]::GetFolderPath("Desktop")) "IGRUS.lnk")  = ""
}
foreach ($path in $places.Keys) {
    $link = $shell.CreateShortcut($path)
    $link.TargetPath = $pythonw
    $link.Arguments = "`"$(Join-Path $PSScriptRoot 'igrus_launcher.pyw')`""
    $link.WorkingDirectory = $PSScriptRoot
    $link.Description = "Open IGRUS"
    if ($places[$path]) { $link.Hotkey = $places[$path] }
    $link.Save()
    Write-Host "Created $path"
}
