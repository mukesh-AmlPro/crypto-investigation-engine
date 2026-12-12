#!/usr/bin/powershell
<#
.SYNOMSIS
Windows watchdog: monitors a target process and restarts it on unexpected exit.

.USAGE
.\watchdog.ps1 -ProcessName "myapp.exe" -MaxRestarts 5 -RestartDelay 5

.PARAMETER ProcessName
Name of the process (without .exe) to monitor.

.PARAMETER MaxRestarts
Maximum number of restart attempts before giving up.

.PARAMETER RestartDelay
Seconds to wait before restarting after a crash.

.DESCRIPTION
Loops forever (until MaxRestarts exhausted), checking if the process is running.
If not, it starts \"<ProcessName>.exe\" from the current directory and waits
RestartDelay seconds before the next check.
All restart events are logged to %USERPROFILE%\amlpro-nvidia\coordination\watchdog.log.
#>

param(
    [string]$ProcessName,
    [int]$MaxRestarts = 5,
    [int]$RestartDelay = 5
)

if(-not $ProcessName){ Write-Error "ProcessName is required"; exit 1 }

$coordDir = Join-Path $env:USERPROFILE\amlpro-nvidia\coordination
$logPath = Join-Path $coordDir "watchdog.log"
if(-not (Test-Path $coordDir)) { New-Item -ItemType Directory -Path $coordDir -Force | Out-Null }

$restartCount = 0

Write-Host "Watchdog started monitoring '$ProcessName' (max restarts: $MaxRestarts)"

while($restartCount -lt $MaxRestarts){
    # Check if process is running
    $proc = Get-Process -Name $ProcessName -ErrorAction SilentlyContinue
    if($proc){
        # Process is alive; sleep a bit then continue
        Start-Sleep -Seconds 5
    }
    else{
        $restartCount++
        Write-Host "Process '$ProcessName' not running (restart $restartCount/$MaxRestarts)"
        # Log the event
        "$(Get-Date -Format o) | Restart $restartCount | Starting $ProcessName.exe" | Out-File -FilePath $logPath -Append
        # Start the process
        $exePath = Join-Path (Get-Location) "$ProcessName.exe"
        if(Test-Path $exePath){
            Start-Process -FilePath $exePath -ErrorAction SilentlyContinue
            Write-Host "Started $exePath"
        }
        else{
            Write-Warning "$exePath not found in current directory"
        }
        # Wait before next check
        Start-Sleep -Seconds $RestartDelay
    }
}

Write-Host "Watchdog stopped after $restartCount restarts (limit reached)."
