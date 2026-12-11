[CmdletBinding(SupportsShouldProcess = $true, ConfirmImpact = 'Medium')]
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet('install', 'start', 'stop', 'uninstall')]
    [string]$Action,
    [string]$RuntimeHome,
    [switch]$Quiet,
    [switch]$RemoveEnvironment,
    [switch]$PurgeUserData
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if (-not $RuntimeHome) {
    if (-not $env:LOCALAPPDATA) { throw 'LOCALAPPDATA is unavailable; provide -RuntimeHome.' }
    $RuntimeHome = Join-Path $env:LOCALAPPDATA 'AMLProJarvis'
}
$RuntimeHome = [System.IO.Path]::GetFullPath($RuntimeHome)
$VenvPath = [System.IO.Path]::GetFullPath((Join-Path $RuntimeHome 'venv'))
$PythonExe = Join-Path $VenvPath 'Scripts\python.exe'
$ProcessRecord = Join-Path $RuntimeHome 'service.json'
$TokenFile = Join-Path $RuntimeHome 'access-token'
$Requirements = Join-Path $PSScriptRoot 'requirements.txt'

function Get-TrackedProcess($record) {
    try {
        $proc = Get-CimInstance Win32_Process -Filter "ProcessId = $($record.pid)" -ErrorAction Stop
        if (-not $proc) { return $null }
        $expectedExe = [System.IO.Path]::GetFullPath([string]$record.python_exe)
        $actualExe = [System.IO.Path]::GetFullPath([string]$proc.ExecutablePath)
        if (-not $actualExe.Equals($expectedExe, [System.StringComparison]::OrdinalIgnoreCase)) { return $null }
        if (-not ([string]$proc.CommandLine).Contains('-m jarvis')) { return $null }
        $p = Get-Process -Id ([int]$record.pid) -ErrorAction Stop
        $expectedTicks = ([DateTimeOffset]::Parse([string]$record.started_utc)).UtcDateTime.Ticks
        $actualTicks = $p.StartTime.ToUniversalTime().Ticks
        if ([Math]::Abs($actualTicks - $expectedTicks) -gt [TimeSpan]::FromSeconds(3).Ticks) { return $null }
        return $p
    } catch {
        return $null
    }
}

function Read-Record {
    if (-not (Test-Path -LiteralPath $ProcessRecord -PathType Leaf)) { return $null }
    try { return (Get-Content -LiteralPath $ProcessRecord -Raw | ConvertFrom-Json) }
    catch { throw "The JARVIS process record is unreadable; inspect it before continuing: $ProcessRecord" }
}

function Test-LoopbackPort([int]$Port) {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $async = $client.BeginConnect('127.0.0.1', $Port, $null, $null)
        if (-not $async.AsyncWaitHandle.WaitOne(300)) { return $false }
        $client.EndConnect($async)
        return $true
    } catch { return $false }
    finally { $client.Close() }
}

function Get-AccessUrl([int]$Port) {
    if (-not (Test-Path -LiteralPath $TokenFile -PathType Leaf)) { return $null }
    $token = (Get-Content -LiteralPath $TokenFile -Raw).Trim()
    if (-not $token) { return $null }
    try {
        $response = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/api/actions" -Headers @{ 'X-Jarvis-Token' = $token } -TimeoutSec 2 -UseBasicParsing
        if ($response.StatusCode -ne 200) { return $null }
        return "http://127.0.0.1:$Port/#token=$token"
    } catch { return $null }
}

function Show-RunningMessage($url) {
    if ($Quiet) { Write-Output 'JARVIS is running on loopback; private URL output suppressed.' }
    elseif ($url) { Write-Output "JARVIS ready: $url" }
    else { Write-Output 'JARVIS is running on loopback; run start again to retrieve the private URL.' }
}

switch ($Action) {
    'install' {
        New-Item -ItemType Directory -Path $RuntimeHome -Force | Out-Null
        $launcher = Get-Command py -ErrorAction SilentlyContinue
        if ($launcher) {
            & $launcher.Source -3.12 -m venv $VenvPath
            if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 was not available through the py launcher.' }
        } else {
            $launcher = Get-Command python -ErrorAction SilentlyContinue
            if (-not $launcher) { throw 'Install Python 3.12 from python.org, then rerun this command.' }
            & $launcher.Source -m venv $VenvPath
            if ($LASTEXITCODE -ne 0) { throw 'Python could not create the JARVIS virtual environment.' }
        }
        if (-not (Test-Path -LiteralPath $PythonExe -PathType Leaf)) { throw "Virtual environment is incomplete: $VenvPath" }
        & $PythonExe -m pip install --disable-pip-version-check -r $Requirements
        if ($LASTEXITCODE -ne 0) { throw 'JARVIS dependency installation failed.' }
        $marker = @{ schema = 1; repository_root = $RepoRoot; created_utc = [DateTime]::UtcNow.ToString('o') } | ConvertTo-Json -Compress
        Set-Content -LiteralPath (Join-Path $VenvPath 'amlpro-jarvis-install.json') -Value $marker -Encoding UTF8
        $runtimeMarker = @{ schema = 1; repository_root = $RepoRoot; runtime_home = $RuntimeHome } | ConvertTo-Json -Compress
        Set-Content -LiteralPath (Join-Path $RuntimeHome 'amlpro-jarvis-runtime.json') -Value $runtimeMarker -Encoding UTF8
        Write-Output "JARVIS installed for the current Windows user. Environment: $VenvPath"
    }
    'start' {
        if (-not (Test-Path -LiteralPath $PythonExe -PathType Leaf)) { throw 'JARVIS is not installed. Run the install action first.' }
        New-Item -ItemType Directory -Path $RuntimeHome -Force | Out-Null
        $port = 8765
        if ($env:JARVIS_PORT) {
            if (-not [int]::TryParse($env:JARVIS_PORT, [ref]$port) -or $port -lt 1024 -or $port -gt 65535) {
                throw 'JARVIS_PORT must be a valid unprivileged TCP port.'
            }
        }
        $existing = Read-Record
        if ($existing) {
            $tracked = Get-TrackedProcess $existing
            if ($tracked) {
                Show-RunningMessage (Get-AccessUrl $port)
                break
            }
            Remove-Item -LiteralPath $ProcessRecord -Force
        }
        if (Test-LoopbackPort $port) { throw "Port $port is already in use; no process was stopped." }
        $stamp = [DateTime]::UtcNow.ToString('yyyyMMdd-HHmmss')
        $stdout = Join-Path $RuntimeHome "jarvis-$stamp.out.log"
        $stderr = Join-Path $RuntimeHome "jarvis-$stamp.err.log"
        $oldHome = $env:JARVIS_HOME
        $oldQuiet = $env:JARVIS_QUIET_START
        try {
            $env:JARVIS_HOME = $RuntimeHome
            $env:JARVIS_QUIET_START = '1'
            $proc = Start-Process -FilePath $PythonExe -ArgumentList @('-m', 'jarvis') -WorkingDirectory $RepoRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput $stdout -RedirectStandardError $stderr
        } finally {
            $env:JARVIS_HOME = $oldHome
            $env:JARVIS_QUIET_START = $oldQuiet
        }
        Start-Sleep -Milliseconds 750
        if (-not (Get-Process -Id $proc.Id -ErrorAction SilentlyContinue)) {
            throw "JARVIS exited during startup. Review sanitized runtime logs in $RuntimeHome."
        }
        $record = @{
            pid = $proc.Id
            python_exe = $PythonExe
            repository_root = $RepoRoot
            started_utc = $proc.StartTime.ToUniversalTime().ToString('o')
        } | ConvertTo-Json -Compress
        $temporaryRecord = "$ProcessRecord.tmp"
        Set-Content -LiteralPath $temporaryRecord -Value $record -Encoding UTF8
        Move-Item -LiteralPath $temporaryRecord -Destination $ProcessRecord -Force
        $url = $null
        for ($attempt = 0; $attempt -lt 30 -and -not $url; $attempt++) {
            if (-not (Get-Process -Id $proc.Id -ErrorAction SilentlyContinue)) { break }
            $url = Get-AccessUrl $port
            if (-not $url) { Start-Sleep -Seconds 1 }
        }
        if (-not $url) {
            Stop-Process -Id $proc.Id -ErrorAction SilentlyContinue
            Remove-Item -LiteralPath $ProcessRecord -Force -ErrorAction SilentlyContinue
            throw 'JARVIS did not pass its authenticated loopback readiness check. No token was written to logs.'
        }
        Show-RunningMessage $url
    }
    'stop' {
        $record = Read-Record
        if (-not $record) { Write-Output 'No JARVIS process is registered.'; break }
        $proc = Get-TrackedProcess $record
        if (-not $proc) {
            Remove-Item -LiteralPath $ProcessRecord -Force
            Write-Output 'Removed a stale JARVIS process record; no unrelated process was stopped.'
            break
        }
        Stop-Process -Id $proc.Id -ErrorAction Stop
        try { Wait-Process -Id $proc.Id -Timeout 10 -ErrorAction SilentlyContinue } catch {}
        if (Get-Process -Id $proc.Id -ErrorAction SilentlyContinue) {
            throw 'JARVIS did not stop within 10 seconds; process was not force-killed.'
        }
        Remove-Item -LiteralPath $ProcessRecord -Force -ErrorAction SilentlyContinue
        Write-Output 'JARVIS stopped.'
    }
    'uninstall' {
        $record = Read-Record
        if ($record) {
            $proc = Get-TrackedProcess $record
            if ($proc) {
                Stop-Process -Id $proc.Id -ErrorAction Stop
                try { Wait-Process -Id $proc.Id -Timeout 10 -ErrorAction SilentlyContinue } catch {}
                if (Get-Process -Id $proc.Id -ErrorAction SilentlyContinue) { throw 'JARVIS did not stop; uninstall stopped safely.' }
            }
            Remove-Item -LiteralPath $ProcessRecord -Force -ErrorAction SilentlyContinue
        }
        if ($RemoveEnvironment) {
            $markerPath = Join-Path $VenvPath 'amlpro-jarvis-install.json'
            if (-not (Test-Path -LiteralPath $markerPath -PathType Leaf)) {
                throw "Refusing to remove an environment without the AMLPro JARVIS install marker: $VenvPath"
            }
            $marker = Get-Content -LiteralPath $markerPath -Raw | ConvertFrom-Json
            if ([string]$marker.repository_root -ne $RepoRoot) { throw 'Install marker belongs to a different repository; refusing removal.' }
            if ($PSCmdlet.ShouldProcess($VenvPath, 'Remove the AMLPro JARVIS virtual environment')) {
                Remove-Item -LiteralPath $VenvPath -Recurse -Force
            }
        }
        if ($PurgeUserData -and (Test-Path -LiteralPath $RuntimeHome)) {
            $runtimeMarkerPath = Join-Path $RuntimeHome 'amlpro-jarvis-runtime.json'
            if (-not (Test-Path -LiteralPath $runtimeMarkerPath -PathType Leaf)) { throw 'Refusing to purge a directory without the AMLPro JARVIS runtime marker.' }
            $runtimeMarker = Get-Content -LiteralPath $runtimeMarkerPath -Raw | ConvertFrom-Json
            if ([string]$runtimeMarker.repository_root -ne $RepoRoot -or [string]$runtimeMarker.runtime_home -ne $RuntimeHome) { throw 'Runtime marker does not match this repository and path; refusing purge.' }
            if ($PSCmdlet.ShouldProcess($RuntimeHome, 'Permanently delete JARVIS access token, audit history and logs')) {
                Remove-Item -LiteralPath $RuntimeHome -Recurse -Force
            }
        } else {
            Write-Output "User data and the access token are preserved in $RuntimeHome."
        }
        Write-Output 'JARVIS uninstall action completed.'
    }
}
