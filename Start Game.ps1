$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

# Reuse a real Python if available. Do not use Windows Store execution aliases.
$candidates = @(
    "$PSScriptRoot\.runtime\python.exe",
    "D:\AI\flux\required\strata\terminal\current\python\python.exe"
)
$python = $null
foreach ($candidate in $candidates) {
    if (Test-Path $candidate) { $python = $candidate; break }
}
if (-not $python) {
    foreach ($name in @('python', 'python3')) {
        $command = Get-Command $name -ErrorAction SilentlyContinue
        if ($command -and $command.Source -notlike '*\WindowsApps\*') {
            $python = $command.Source
            break
        }
    }
}
if (-not $python) {
    Write-Host 'No Python runtime found. Downloading official portable Python into this folder...'
    $runtime = Join-Path $PSScriptRoot '.runtime'
    New-Item -ItemType Directory -Force $runtime | Out-Null
    $zip = Join-Path $runtime 'python.zip'
    Invoke-WebRequest 'https://www.python.org/ftp/python/3.13.12/python-3.13.12-embed-amd64.zip' -OutFile $zip
    Expand-Archive -Path $zip -DestinationPath $runtime -Force
    # Enable the script directory as an import path for the embeddable distribution.
    $pth = Get-ChildItem $runtime -Filter 'python*._pth' | Select-Object -First 1
    Add-Content $pth.FullName '..'
    $python = Join-Path $runtime 'python.exe'
}

Write-Host ''
Write-Host 'EARTHBOUND - http://127.0.0.1:8765' -ForegroundColor Green
Write-Host 'Keep this window open while playing. Start Strata separately.'
& $python "$PSScriptRoot\server.py" --host 0.0.0.0 --open-browser
if ($LASTEXITCODE -ne 0) {
    Write-Host 'The server stopped. The error is shown above.' -ForegroundColor Yellow
    Read-Host 'Press Enter to close'
}
