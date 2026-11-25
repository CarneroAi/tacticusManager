$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$data = Join-Path $root 'data'
New-Item -ItemType Directory -Force -Path $data | Out-Null
$trayPidFile = Join-Path $data 'tray.pid'
$trayExe = Join-Path $root 'TacticusManagementTray.exe'
$serverUrl = 'http://127.0.0.1:65501/'
$trayAlive = $false
if (Test-Path -LiteralPath $trayPidFile) {
    $parts = (Get-Content -LiteralPath $trayPidFile -Raw).Trim().Split(',')
    if ($parts.Count -eq 2) {
        try {
            $p = Get-Process -Id ([int]$parts[0]) -ErrorAction Stop
            if ($p.ProcessName -eq 'TacticusManagementTray' -and $p.StartTime.ToUniversalTime().Ticks -eq [long]$parts[1]) { $trayAlive = $true }
        } catch { }
    }
}
if ($trayAlive) {
    try { Invoke-WebRequest -UseBasicParsing -Uri $serverUrl -TimeoutSec 2 | Out-Null; Start-Process $serverUrl }
    catch { Set-Content -LiteralPath (Join-Path $data 'start-server.req') -Value 'start' -Encoding ascii }
    exit 0
}
if (-not (Test-Path -LiteralPath $trayExe)) { throw 'TacticusManagementTray.exe is missing. Rebuild the project first.' }
Start-Process -FilePath $trayExe -WorkingDirectory $root -WindowStyle Hidden | Out-Null
