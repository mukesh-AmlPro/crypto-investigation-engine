#!/usr/bin/powershell
<#
.SYNOPSIS
Switch the active development agent between Codex and NVIDIA.

.USAGE
.\switch_agent.ps1 -Mode Codex
.\switch_agent.ps1 -Mode NVIDIA

.PARAMETER Mode
Either "Codex" or "NVIDIA". Sets the environment variable AGENT_MODE and
writes a marker file indicating the current agent.

.DESCRIPTION
Updates the environment variable AGENT_MODE in the current session and
creates/updates a marker file at
C:\Users\Admin\amlpro-nvidia\coordination\agent_mode.txt.
This can be used by other scripts to adapt behaviour (e.g., which
model to call, which worktree to operate in).

.LOCATION
C:\Users\Admin\amlpro-nvidia\coordination\switch_agent.ps1
#>

param(
    [ValidateSet("Codex","NVIDIA")]
    [string]$Mode
)

if(-not $Mode){
    Write-Error "Mode is required; supply 'Codex' or 'NVIDIA'"
    exit 1
}

$coordDir = "C:\Users\Admin\amlpro-nvidia\coordination"
if(-not (Test-Path $coordDir)) { New-Item -ItemType Directory -Path $coordDir -Force | Out-Null }

$markerPath = Join-Path $coordDir "agent_mode.txt"

# Set the environment variable for the current PowerShell session
$env:AGENT_MODE = $Mode

# Write marker file
Set-Content -Path $markerPath -Value $Mode -Encoding UTF8

Write-Host "Agent mode switched to $Mode (marker written to $markerPath)"
