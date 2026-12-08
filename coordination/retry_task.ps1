#!/usr/bin/powershell
param(
    [int]$MaxRetries = 3,
    [int]$BackoffSeconds = 1,
    [scriptblock]$ScriptBlock
)

if(-not $ScriptBlock){ Write-Error "ScriptBlock is required"; exit 1 }

$logPath = Join-Path $env:USERPROFILE\amlpro-nvidia\coordination "retry.log"
# precompute exponential backoff delays (seconds)
$waitTimes = @(1,2,4) # corresponds to attempts 1,2,3
$attempt = 0
$success = $false

while($attempt -lt $MaxRetries){
    $attempt++
    Write-Host "Retry attempt ${attempt}/$MaxRetries"
    try {
        $result = & $ScriptBlock
        if($result -eq $true){
            Write-Host "Success on attempt ${attempt}"
            $success = $true
            break
        }
        else{
            Write-Host "ScriptBlock returned false (attempt ${attempt})"
        }
    }
    catch{
        Write-Host "Exception on attempt ${attempt}: $_"
    }

    if($attempt -lt $MaxRetries){
        $wait = $waitTimes[$attempt]  # $attempt is 1-based, array 0-based so use $attempt-1 but we pre-set for 1,2,3
        Write-Host "Waiting ${wait} seconds before next retry..."
        Start-Sleep -Seconds $wait
        "${attempt} failure, next retry in ${wait} s" | Out-File -FilePath $logPath -Append
    }
}

if($success){
    Write-Host "Task succeeded after ${attempt} attempt(s)."
    exit 0
}
else{
    Write-Error "Task failed after $MaxRetries attempts."
    exit 1
}
