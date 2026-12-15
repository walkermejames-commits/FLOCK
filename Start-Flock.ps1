param(
    [ValidateRange(1024, 65535)]
    [int]$Port = 8765
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path

Push-Location $repoRoot
try {
    $pythonVersion = & py -3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
    if ($LASTEXITCODE -ne 0) {
        throw 'Python 3.11+ was not found through the Windows py launcher. Install Python from python.org and enable the launcher.'
    }

    $version = [version]$pythonVersion.Trim()
    if ($version -lt [version]'3.11') {
        throw "Flock requires Python 3.11 or newer; py -3 selected $version."
    }

    Write-Host "Starting Flock on http://127.0.0.1:$Port/"
    Write-Host 'Keep this terminal open. Use the one-session code printed below to sign in.'
    & py -3 -m flock_app desk --port $Port
    if ($LASTEXITCODE -ne 0) {
        throw "Flock stopped with exit code $LASTEXITCODE. Check whether port $Port is already in use."
    }
}
finally {
    Pop-Location
}
