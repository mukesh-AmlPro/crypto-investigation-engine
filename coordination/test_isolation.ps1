#!/usr/bin/powershell
<#
.SYNOPSIS
Verify that NVIDIA coordination scripts do not modify the original Codex workspace.

.USAGE
.\test_isolation.ps1

.DESCRIPTION
1. Records the current git status of the Codex workspace
   (C:\Users\Admin\crypto-investigation-engine).
2. Executes a sample NVIDIA coordination command (e.g., switch_agent).
3. Records the git status after the command.
4. Compares the two statuses; reports any changes.
5. Outputs a pass/fail result and a brief log.

.LOCATION
C:\Users\Admin\amlpro-nvidia\coordination\test_isolation.ps1
#>

# Paths
$codexRepo = "C:\Users\Admin\crypto-investigation-engine"
$nvidiaCoord = "C:\Users\Admin\amlpro-nvidia\coordination"

# Record pre-status
$preStatus = git -C $codexRepo status --short
$preHash = git -C $codexRepo rev-parse HEAD

Write-Host "=== Codex workspace pre-condition ===" -ForegroundColor Cyan
Write-Host "HEAD: $preHash"
Write-Host "Status:`n$preStatus"

# Execute a coordination command (example: switch agent to NVIDIA)
$switchResult = powershell -ExecutionPolicy Bypass -File "$nvidiaCoord\switch_agent.ps1" -Mode NVIDIA
Write-Host "Switch agent result:`n$switchResult"

# Record post-status
$postStatus = git -C $codexRepo status --short
$postHash = git -C $codexRepo rev-parse HEAD

Write-Host "`n=== Codex workspace post-condition ===" -ForegroundColor Cyan
Write-Host "HEAD: $postHash"
Write-Host "Status:`n$postStatus"

# Compare
if($preStatus -eq $postStatus){
    Write-Host "`nRESULT: PASS – Codex workspace unchanged." -ForegroundColor Green
}
else{
    Write-Host "`nRESULT: FAIL – Codex workspace changed!" -ForegroundColor Red
    Write-Host "Diff:`n$postStatus"
}

# Also record a log file for audit
$logPath = Join-Path $nvidiaCoord "isolation_log.txt"
"$((Get-Date).ToString('o')) | Pre: $preStatus | Post: $postStatus | Result: $(if($preStatus -eq $postStatus){'PASS'} else{'FAIL'})" | Out-File -FilePath $logPath -Append
