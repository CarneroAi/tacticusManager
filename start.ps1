$ErrorActionPreference = 'Stop'
$trayExe = Join-Path $PSScriptRoot 'TacticusManagementTray.exe'
Start-Process -FilePath $trayExe -WorkingDirectory $PSScriptRoot -WindowStyle Hidden
