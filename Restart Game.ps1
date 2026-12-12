$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

try {
    $serverPath = Join-Path $PSScriptRoot 'server.py'
    $serverPattern = '(?i)(?:^|[\s"])' + [regex]::Escape($serverPath) + '(?=["\s]|$)'
    $servers = @(Get-CimInstance Win32_Process | Where-Object {
        $_.Name -match '^python(?:w|3(?:\.\d+)?)?\.exe$' -and
        $_.CommandLine -match $serverPattern
    })

    foreach ($server in $servers) {
        Write-Host "Stopping game server (PID $($server.ProcessId))..."
        Stop-Process -Id $server.ProcessId -ErrorAction Stop
        Wait-Process -Id $server.ProcessId -Timeout 10 -ErrorAction SilentlyContinue
    }

    # Never terminate an unrelated application just because it uses this port.
    $listeners = @(Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue)
    if ($listeners.Count -gt 0) {
        throw 'Port 8765 is still in use. Close the application using it, then try again. No unrelated processes were stopped.'
    }

    Write-Host 'Starting the game server. Saved games are preserved.' -ForegroundColor Green
    & (Join-Path $PSScriptRoot 'Start Game.ps1')
    exit $LASTEXITCODE
}
catch {
    Write-Host "Could not restart the game server: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
