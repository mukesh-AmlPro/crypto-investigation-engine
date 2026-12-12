#!/usr/bin/powershell
<#
.SYNOPSIS
Persist and load a checkpoint for a given task.

.USAGE
.\checkpoint.ps1 -Save -TaskId "NVIDIA-001" -State @{status="created"}
.\checkpoint.ps1 -Load -TaskId "NVIDIA-001"

.PARAMETER Save
Indicates to save a checkpoint.

.PARAMETER Load
Indicates to load a checkpoint.

.PARAMETER TaskId
The task identifier.

.PARAMETER State
A hashtable of state data to persist (used with -Save).

.DESCRIPTION
Saves a JSON snapshot under C:\Users\Admin\amlpro-nvidia\coordination\checkpoints\<TaskId>.json.
If -Load is used, outputs the stored state as a hashtable.
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)]
    [ValidateSet("Save","Load")]
    [string]$Mode,

    [string]$TaskId,

    [hashtable]$State
)

$coordRoot = "C:\Users\Admin\amlpro-nvidia\coordination"
$checkpointsDir = Join-Path $coordRoot "checkpoints"
if(-not (Test-Path $checkpointsDir)) { New-Item -ItemType Directory -Path $checkpointsDir -Force | Out-Null }

$filePath = Join-Path $checkpointsDir "$TaskId.json"

if($Mode -eq "Save"){
    if(-not $State){ Write-Error "State hashtable is required for saving"; exit 1 }
    $obj = @{ task_id = $TaskId; timestamp = (Get-Date).ToString("o"); state = $State }
    $obj | ConvertTo-Json -Depth 5 | Set-Content -Path $filePath -Encoding UTF8
    Write-Host "Checkpoint saved to $filePath"
}
elseif($Mode -eq "Load"){
    if(-not (Test-Path $filePath)){
        Write-Warning "No checkpoint file found for task $TaskId"
        return
    }
    $data = Get-Content -Path $filePath -Encoding UTF8 | ConvertFrom-Json
    Write-Host "Loaded checkpoint for task ${TaskId}:"
    $data.state | Write-Host
}
