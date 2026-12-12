#!/usr/bin/powershell
<#
.SYNOPSIS
Provide a free-model fallback response when the primary model is unavailable.

.USAGE
.\free_fallback.ps1 -Prompt "some prompt"

.PARAMETER Prompt
The user prompt to respond to.

.DESCRIPTION
Returns a deterministic rule‑based fallback response. The result is written
to stdout and also appended to C:\Users\Admin\amlpro-nvidia\coordination\fallback.log.

.LOGGING
All attempts and outcomes are logged to fallback.log for audit.
#>

param(
    [string]$Prompt
)

if(-not $Prompt){ Write-Error "Prompt is required"; exit 1 }

$logPath = "C:\Users\Admin\amlpro-nvidia\coordination\fallback.log"
$coordDir = "C:\Users\Admin\amlpro-nvidia\coordination"
if(-not (Test-Path $coordDir)) { New-Item -ItemType Directory -Path $coordDir -Force | Out-Null }

# Deterministic rule‑based fallback
$output = "FALLBACK (rule‑based): I'm not sure, but you might try re‑phrasing your request."

# Write to log
"$((Get-Date).ToString('o')) | Prompt: $Prompt | Response: $output" | Out-File -FilePath $logPath -Append

Write-Host $output
