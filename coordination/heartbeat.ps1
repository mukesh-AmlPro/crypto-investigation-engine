#!/usr/bin/powershell
<#
.SYNOPSIS
Local progress heartbeat: writes a timestamped line to a log file every 2 minutes.

.USAGE
.\heartbeat.ps1 -LogPath "C:\Users\Admin\amlpro-nvidia\coordination\heartbeat.log"

.DESCRIPTION
Runs indefinitely, outputting a line like "Heartbeat @ 2026-12-08T23:00:00Z" to the specified log file.
The script can be stopped with Ctrl-C. It does not perform any Git operations or CI triggers.

.LOCATION
C:\Users\Admin\amlpro-nvidia\coordination\heartbeat.ps1
#>

param(
    [string]$LogPath = "C:\Users\Admin\amlpro-nvidia\coordination\heartbeat.log"
)

if(-not $LogPath){ Write-Error "LogPath is required"; exit 1 }

$dir = Split-Path $LogPath
if(-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }

Write-Host "Starting heartbeat; logging to $LogPath (press Ctrl-C to stop)"

# Loop forever, write every 2 minutes (120 seconds)
while($true){
    $timestamp = (GetDate).ToString("o")
    $line = "Heartbeat @ $timestamp"
    Write-Host $line
    Add-Content -Path $LogPath -Value $line
    Start-Sleep -Seconds 120
}
