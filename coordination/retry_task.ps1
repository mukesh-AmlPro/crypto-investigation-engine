#!/usr/bin/powershell
<#
.SYNOPSIS
Execute a script block with bounded retries and exponential backoff.

.USAGE
.\retry_task.ps1 -MaxRetries 3 -BackoffSeconds 1 -ScriptBlock { ... }

.PARAMETER MaxRetries
Maximum number of attempts (including the first).

.PARAMETER BackoffSeconds
Initial backoff delay in seconds; doubled after each failure.

.PARAMETER ScriptBlock
The code to execute. Should return $true on success or $false/throw on failure.

.DESCRIPTION
Retries the ScriptBlock up to MaxRetries times, waiting BackoffSeconds,
2*BackoffSeconds, 4*BackoffSeconds, … between attempts.
The function returns $true if any attempt succeeded, $false otherwise.
It also records the attempt number and error message in $env:RETRY_LOG
for audit purposes.

.LOGGING
Writes to console and optionally to %USERPROFILE%\amlpro-nvidia\coordination\retry.log
#>

param(
    [int]$MaxRetries = 3,
    [int]$BackoffSeconds = 1,
    [scriptblock]$ScriptBlock
)

if(-not $ScriptBlock){ Write-Error "ScriptBlock is required"; exit 1 }

$logPath = Join-Path $env:USERPROFILE\amlpro-nvidia\coordination "retry.log"
$attempt = 0
$success = $false

while($attempt -lt $MaxRetries){
    $attempt++
    Write-Host "Retry attempt $attempt/$MaxRetries"
    try {
        $result = & $ScriptBlock
        if($result -eq $true){
            Write-Host "Success on attempt $attempt"
            $success = $true
            break
        }
        else{
            Write-Host "ScriptBlock returned false (attempt $attempt)"
        }
    }
    catch{
        Write-Host "Exception on attempt $attempt: $_"
    }

    if($attempt -lt $MaxRetries){
        $wait = $BackoffSeconds * (2 ** ($attempt - 1))
        Write-Host "Waiting $wait seconds before next retry..."
        Start-Sleep -Seconds $wait
        # Append retry info
        "$attempt failure, next retry in $wait s" | Out-File -FilePath $logPath -Append
    }
}

if($success){
    Write-Host "Task succeeded after $attempt attempt(s)."
    exit 0
}
else{
    Write-Error "Task failed after $MaxRetries attempts."
    exit 1
}
