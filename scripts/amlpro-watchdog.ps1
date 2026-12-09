[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('Run','Install','Stop','Enable')][string]$Action,
    [guid]$SessionId,
    [string]$Repo = 'C:\Users\Admin\crypto-investigation-engine',
    [string]$Python = 'python.exe',
    [string]$Owner = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
)

$ErrorActionPreference = 'Stop'
if ($Action -in @('Run','Install') -and $SessionId -eq [guid]::Empty) {
    throw 'Run and Install require a non-empty Codex session ID.'
}
$Repo = (Resolve-Path -LiteralPath $Repo).Path
$taskName = 'AMLPro Development Watchdog'
$state = Join-Path $Repo '.phase-a-tmp\watchdog'
$stopFile = Join-Path $state 'STOP'
$runner = Join-Path $PSScriptRoot 'amlpro_watchdog.py'

switch ($Action) {
    'Run' {
        & $Python $runner --repo $Repo --state $state --session-id $SessionId.ToString()
        exit $LASTEXITCODE
    }
    'Install' {
        $pythonPath = (Get-Command $Python -CommandType Application).Source
        $shellPath = (Get-Command powershell.exe -CommandType Application).Source
        $scriptPath = $PSCommandPath
        $arguments = '-NoProfile -NonInteractive -File "{0}" -Action Run -SessionId {1} -Repo "{2}" -Python "{3}"' -f $scriptPath,$SessionId,$Repo,$pythonPath
        $taskAction = New-ScheduledTaskAction -Execute $shellPath -Argument $arguments -WorkingDirectory $Repo
        $interval = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 5)
        $logon = New-ScheduledTaskTrigger -AtLogOn -User $owner
        $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 4)
        $principal = New-ScheduledTaskPrincipal -UserId $owner -LogonType Interactive -RunLevel Limited
        Register-ScheduledTask -TaskName $taskName -Action $taskAction -Trigger @($interval,$logon) -Settings $settings -Principal $principal
    }
    'Stop' {
        New-Item -ItemType Directory -Path $state -Force | Out-Null
        New-Item -ItemType File -Path $stopFile -Force | Out-Null
        Disable-ScheduledTask -TaskName $taskName | Out-Null
        Stop-ScheduledTask -TaskName $taskName
    }
    'Enable' {
        Enable-ScheduledTask -TaskName $taskName | Out-Null
        if (Test-Path -LiteralPath $stopFile) { Remove-Item -LiteralPath $stopFile }
    }
}
