# Registers a daily Windows task that runs the collector.
# Remove it later with: Unregister-ScheduledTask -TaskName WatchSnapshot -Confirm:$false
param([string]$Time = "12:00")

$root = Split-Path -Parent $PSScriptRoot
# pythonw runs without opening a console window
$python = Join-Path (Split-Path -Parent (Get-Command python -ErrorAction Stop).Source) "pythonw.exe"

$action = New-ScheduledTaskAction -Execute $python -Argument "-m pipeline.collect" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Daily -At $Time
# run late if the PC was off or asleep at the set time
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 2)

Register-ScheduledTask -TaskName "WatchSnapshot" -Action $action -Trigger $trigger -Settings $settings `
    -Description "Daily watch listing snapshot" -Force
