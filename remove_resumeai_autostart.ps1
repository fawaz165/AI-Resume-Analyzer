$ErrorActionPreference = 'Stop'

$TaskName = 'ResumeAI AutoStart'
$StartupLink = Join-Path ([Environment]::GetFolderPath('Startup')) 'ResumeAI AutoStart.cmd'

Write-Host '============================================================'
Write-Host '          Removing ResumeAI Automatic Startup               '
Write-Host '============================================================'

$task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($task) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "Unregistered scheduled task '$TaskName'."
} else {
    Write-Host "Scheduled task '$TaskName' is not currently registered."
}

if (Test-Path -LiteralPath $StartupLink) {
    Remove-Item -LiteralPath $StartupLink -Force
    Write-Host "Removed legacy startup shortcut '$StartupLink'."
}

Write-Host 'Project files, databases, and ngrok user credentials were preserved untouched.'
