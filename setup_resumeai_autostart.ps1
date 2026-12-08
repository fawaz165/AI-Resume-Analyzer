param(
    [string]$NgrokDomain = ''
)

$ErrorActionPreference = 'Stop'

$TaskName = 'ResumeAI AutoStart'
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$AutostartScript = Join-Path $ProjectRoot 'resumeai_autostart.ps1'
$BackendPy = Join-Path $ProjectRoot 'backend\venv\Scripts\python.exe'
$FrontendVite = Join-Path $ProjectRoot 'frontend\node_modules\vite\bin\vite.js'
$AppDataRoot = Join-Path $env:LOCALAPPDATA 'ResumeAI'
$NgrokDomainFile = Join-Path $AppDataRoot 'ngrok-domain.txt'
$LogFile = Join-Path $AppDataRoot 'logs\autostart.log'

Write-Host '============================================================'
Write-Host '        ResumeAI Automatic Logon Setup (Task Scheduler)      '
Write-Host '============================================================'

if (!(Test-Path -LiteralPath $AutostartScript)) {
    throw "Missing autostart script: $AutostartScript"
}
if (!(Test-Path -LiteralPath $BackendPy)) {
    throw "Backend virtual environment missing at $BackendPy. Run start_project.bat first."
}
if (!(Test-Path -LiteralPath $FrontendVite)) {
    Write-Warning "Frontend dependencies not found at $FrontendVite. Run 'npm install' in frontend\ before next logon."
}

New-Item -ItemType Directory -Path (Join-Path $AppDataRoot 'logs') -Force | Out-Null

if ($NgrokDomain -and $NgrokDomain.Trim()) {
    $cleanDomain = ($NgrokDomain.Trim() -replace '^https?://', '').TrimEnd('/')
    if ($cleanDomain -notmatch '^[A-Za-z0-9.-]+\.[A-Za-z]{2,}$') {
        throw "Invalid -NgrokDomain '$NgrokDomain'. Provide a hostname such as your-name.ngrok-free.app (never an authtoken)."
    }
    Set-Content -LiteralPath $NgrokDomainFile -Value $cleanDomain -Encoding ascii -NoNewline
    Write-Host "Saved static ngrok domain outside Git repo: $cleanDomain ($NgrokDomainFile)"
}

$psExe = (Get-Command powershell.exe -ErrorAction Stop).Source
$actionArgs = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$AutostartScript`""
$userId = [Security.Principal.WindowsIdentity]::GetCurrent().Name

$action = New-ScheduledTaskAction -Execute $psExe -Argument $actionArgs -WorkingDirectory $ProjectRoot
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $userId
$trigger.Delay = 'PT5S'
$principal = New-ScheduledTaskPrincipal -UserId $userId -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit ([TimeSpan]::Zero)

$existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($existing) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
}

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger $trigger `
    -Principal $principal `
    -Settings $settings `
    -Description 'Automatically starts Ollama, ResumeAI FastAPI backend, Vite frontend, and ngrok tunnel at Windows user logon.' | Out-Null

$registered = Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop
Write-Host "Registered scheduled task '$TaskName' cleanly (State: $($registered.State), User: $userId)."
Write-Host "Autostart logs will be written to: $LogFile"

$ngrokCmd = Get-Command ngrok.exe -ErrorAction SilentlyContinue
if (!$ngrokCmd) {
    Write-Warning 'ngrok.exe was not found on PATH yet. Install ngrok and add your authtoken in ngrok user config before restart.'
}
Write-Host 'Done. To test immediately without rebooting, run: .\resumeai_autostart.ps1'
