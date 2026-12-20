$ErrorActionPreference = 'Stop'
$backendPath = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$pythonPath = Join-Path $backendPath '.venv\Scripts\pythonw.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) { throw "Missing virtual environment executable: $pythonPath" }
$logPath = Join-Path $backendPath 'escalation.log'
$taskArguments = '-m staff.escalation --worker --log-file "' + $logPath + '"'
$action = New-ScheduledTaskAction -Execute $pythonPath -Argument $taskArguments -WorkingDirectory $backendPath
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 1)
$settings = New-ScheduledTaskSettingsSet -Hidden -MultipleInstances IgnoreNew -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName 'UniVoice accepted complaint escalation' -Action $action -Trigger $trigger -Settings $settings -Description 'Continuous acceptance-deadline worker, internal 4/24-hour routing, immediate overdue catch-up and safe retries.' -Force
