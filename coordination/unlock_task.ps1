#!/usr/bin/powershell
<#
.SYNOPSIS
Release an atomic lock held by lock_task.ps1.

.USAGE
.\unlock_task.ps1 -TaskId "NVIDIA-001"

.PARAMETER TaskId
The identifier of the task whose lock to release.

.DESCRIPTION
Deletes the lock file created by lock_task.ps1.
#>

param([string]$TaskId)

if(-not $TaskId){ Write-Error "TaskId is required"; exit 1 }

$coordDir = "C:\Users\Admin\amlpro-nvidia\coordination"
$lockPath = Join-Path $coordDir "$TaskId.lock"

if(-not (Test-Path $lockPath)) {
    Write-Warning "Lock file not found; nothing to release."
    exit 0
}

try {
    Remove-Item -Path $lockPath -Force
    Write-Host "Lock released for task $TaskId"
}
catch {
    Write-Error "Failed to release lock for task ${TaskId}: $_"
    exit 1
}
