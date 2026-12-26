# Register CineSniper to start automatically on Windows logon.
# Note: Monitoring requires the machine to be powered on and awake.
param(
    [string]$TaskName = "CineSniperMonitorDaemon",
    [switch]$Dashboard
)
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$PyExe = Join-Path $RepoRoot "backend\.venv\Scripts\pythonw.exe"
if ($Dashboard -or -not (Test-Path $PyExe)) {
    $PyExe = Join-Path $RepoRoot "backend\.venv\Scripts\python.exe"
}
if (-not (Test-Path $PyExe)) {
    throw "Virtual environment not found at $PyExe. Run setup first."
}
if ($Dashboard) {
    $Action = New-ScheduledTaskAction -Execute $PyExe -Argument "-m app.main" -WorkingDirectory (Join-Path $RepoRoot "backend")
} else {
    $Script = Join-Path $RepoRoot "scripts\run_daemon.py"
    $Action = New-ScheduledTaskAction -Execute $PyExe -Argument "`"$Script`"" -WorkingDirectory $RepoRoot
}
$TaskUser = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$Trigger = New-ScheduledTaskTrigger -AtLogOn -User $TaskUser
$Principal = New-ScheduledTaskPrincipal -UserId $TaskUser -LogonType Interactive -RunLevel Limited
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Principal $Principal -Settings $Settings -Force | Out-Null
Write-Host "Registered Windows startup task '$TaskName'."
