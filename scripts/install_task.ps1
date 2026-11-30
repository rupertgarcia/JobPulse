# Registers a Windows Task Scheduler job that runs one Job Pulse cycle every N minutes.
#
#   - "Run task as soon as possible after a scheduled start is missed" is ON, so when the
#     laptop wakes or you log in, it catches up right away (sources also look back over the gap).
#   - Runs hidden (pythonw.exe), only as you, only when you're logged in so desktop
#     notifications can appear, and only when a network is available.
#   - Never stacks: if a cycle is still running when the next one is due, the new one is skipped.
#
# Usage (normal PowerShell, no admin needed), from the project folder:
#   powershell -ExecutionPolicy Bypass -File scripts\install_task.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\install_task.ps1 -IntervalMinutes 20
#   powershell -ExecutionPolicy Bypass -File scripts\install_task.ps1 -Python "C:\path\to\pythonw.exe"

param(
    [int]$IntervalMinutes = 30,
    [string]$Python = "",
    [string]$TaskName = "JobPulse"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

if (-not $Python) {
    $venv = Join-Path $root ".venv\Scripts\pythonw.exe"
    if (Test-Path $venv) { $Python = $venv }
    else {
        $cmd = Get-Command pythonw.exe -ErrorAction SilentlyContinue
        if ($cmd) { $Python = $cmd.Source }
    }
}
if (-not $Python -or -not (Test-Path $Python)) {
    throw "pythonw.exe not found. Create the venv first (see README) or pass -Python <path to pythonw.exe>."
}

# Fail early if the project isn't set up, rather than failing silently every 30 minutes.
& ($Python -replace "pythonw\.exe$", "python.exe") -c "import requests, yaml, bs4" 2>$null
if ($LASTEXITCODE -ne 0) { throw "Dependencies missing for $Python. Run: pip install -r requirements.txt" }

$action = New-ScheduledTaskAction -Execute $Python -Argument "-m jobpulse run" -WorkingDirectory $root

$repeat = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes $IntervalMinutes) `
    -RepetitionDuration (New-TimeSpan -Days 3650)
$logon = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME

$settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -RunOnlyIfNetworkAvailable `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 25)

$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger @($repeat, $logon) `
    -Settings $settings -Principal $principal -Force `
    -Description "Job Pulse: checks job sources every $IntervalMinutes minutes" | Out-Null

Write-Host "Installed task '$TaskName' (every $IntervalMinutes min, plus at logon)."
Write-Host "  Runs:  $Python -m jobpulse run   (in $root)"
Write-Host "  Log:   $(Join-Path $root 'data\jobpulse.log')"
Write-Host "  Test:  Start-ScheduledTask -TaskName $TaskName   then check the log"
Write-Host "  Remove: powershell -ExecutionPolicy Bypass -File scripts\uninstall_task.ps1"
Write-Host ""
Write-Host "Keep Ollama running (it starts with Windows by default)."
