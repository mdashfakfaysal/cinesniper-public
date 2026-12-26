# Start CineSniper backend + dashboard on http://127.0.0.1:8420
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$PyExe = Join-Path $RepoRoot "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $PyExe)) {
    Write-Error "Virtual environment not found at $PyExe. Run setup first."
}
Set-Location (Join-Path $RepoRoot "backend")
& $PyExe -m app.main
