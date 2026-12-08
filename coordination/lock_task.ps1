#!/usr/bin/powershell
<#
.SYNOPSIS
Acquire an atomic exclusive lock for a given task ID on Windows.

.USAGE
.\lock_task.ps1 -TaskId "NVIDIA-001"

.PARAMETER TaskId
The unique identifier of the task to lock.

.DESCRIPTION
Creates a lock file (<TaskId>.lock) in the coordination directory
and acquires an exclusive handle using .NET FileStream with Share.None.
If the lock is already held, the script exits with error code 1.
The returned handle can be released with Unlock-Task.ps1.

.LOCK FILE LOCATION
C:\Users\Admin\amlpro-nvidia\coordination\<TaskId>.lock
#>

param([string]$TaskId)

if(-not $TaskId){ Write-Error "TaskId is required"; exit 1 }

$coordDir = "C:\Users\Admin\amlpro-nvidia\coordination"
if(-not (Test-Path $coordDir)) { New-Item -ItemType Directory -Path $coordDir -Force | Out-Null }

$lockPath = Join-Path $coordDir "$TaskId.lock"

# Try to create the lock file exclusively; fails if another process holds it
try {
    $fs = [System.IO.File]::Open($lockPath, 'Create', 'ReadWrite', 'None')
    Write-Host "Lock acquired for task $TaskId (PID $pid)"
    # Output the file handle number for the caller to keep
    $fs.Id
}
catch {
    Write-Error "Failed to acquire lock for task $TaskId ; another process may hold it."
    exit 1
}
