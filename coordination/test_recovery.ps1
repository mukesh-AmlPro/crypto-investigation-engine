#!/usr/bin/powershell
<#
.SYNOPSIS
Test automatic interruption and recovery using watchdog and checkpoints.

.USAGE
.\test_recovery.ps1

.DESCRIPTION
1. Starts a child process (timeout /t 10) in the background.
2. Immediately takes a checkpoint (checkpoint.ps1 save).
3. After 3 seconds, kills the child process.
4. The watchdog (watchdog.ps1) should detect the exit and attempt restart.
5. After the watchdog restart, a new checkpoint is taken.
6. Outputs logs of each step.

.LOCATION
C:\Users\Admin\amlpro-nvidia\coordination\test_recovery.ps1
#>

$coordDir = "C:\Users\Admin\amlpro-nvidia\coordination"
if(-not (Test-Path $coordDir)) { New-Item -ItemType Directory -Path $coordDir -Force | Out-Null }
$checkpointsDir = Join-Path $coordDir "checkpoints"
if(-not (Test-Path $checkpointsDir)) { New-Item -ItemType Directory -Path $checkpointsDir -Force | Out-Null }

Write-Host "=== Starting recovery test ===" -ForegroundColor Cyan

# Step 1: Start child process (timeout 10 seconds)
$proc = Start-Process -FilePath "timeout.exe" -ArgumentList "/t 10" -PassThru -ErrorAction Stop
Write-Host "Started child process PID $($proc.Id) (command: timeout /t 10)"

# Step 2: Take initial checkpoint
& "C:\Users\Admin\amlpro-nvidia\coordination\checkpoint.ps1" -Mode Save -TaskId "NVIDIA-008" -State @{status="pre_kill"; pid=$proc.Id}
Write-Host "Checkpoint saved before kill."

# Step 3: Wait then kill the process
Start-Sleep -Seconds 3
Write-Host "Killing child process PID $($proc.Id)"
Stop-Process -Id $proc.Id -Force

# Step 4: Wait for watchdog to detect loss and attempt restart (watchdog monitors 'timeout')
Write-Host "Waiting for watchdog to detect loss and restart (max 8 s)..."
Start-Sleep -Seconds 8

# Step 5: Take checkpoint after supposed restart
& "C:\Users\Admin\amlpro-nvidia\coordination\checkpoint.ps1" -Mode Save -TaskId "NVIDIA-008" -State @{status="post_restart"; pid=$proc.Id}
Write-Host "Checkpoint saved after restart."

# Step 6: List checkpoints
Write-Host "Checkpoints for NVIDIA-008:"
Get-ChildItem -Path (Join-Path $checkpointsDir "NVIDIA-008*.json") | ForEach-Object {
    $content = Get-Content $_.FullName -Raw
    Write-Host "  $($_.Name): $content"
}

Write-Host "=== Recovery test completed ===" -ForegroundColor Cyan
