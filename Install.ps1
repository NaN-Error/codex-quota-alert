# Install for the current Windows account. Existing user settings stay in LocalAppData.
[CmdletBinding()]
param([switch]$NoLaunch)

$ErrorActionPreference = 'Stop'
$taskName = 'Codex Telegram Usage Alert'
$root = Join-Path $env:LOCALAPPDATA 'CodexQuotaAlert'
$environment = Join-Path $root '.venv'
$python = Join-Path $environment 'Scripts\python.exe'
$pythonw = Join-Path $environment 'Scripts\pythonw.exe'
$entry = Join-Path $root 'codex_quota_alert.py'
$shortcutPath = Join-Path ([Environment]::GetFolderPath('Programs')) "$taskName.lnk"
$icon = Join-Path $root 'alerts.ico'
$files = @('services.py', 'power.py', 'reset_alerts.py', 'design.py', 'interface.py', 'codex_quota_alert.py')

if ($env:OS -ne 'Windows_NT') { throw 'Codex Alerts requires Windows.' }
if ([IO.Path]::GetFullPath($PSScriptRoot) -eq [IO.Path]::GetFullPath($root)) {
    throw 'Run Install.ps1 from the source folder, outside the installed app.'
}
$existing = Get-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction SilentlyContinue
if ($existing -and $existing.Actions.Arguments -notlike "*$entry*") {
    throw 'A different task already uses the Codex Telegram Usage Alert name.'
}
if ($existing -and $existing.State -eq 'Running') {
    throw 'A quota check is in progress. Retry when it finishes.'
}
if (Test-Path -LiteralPath (Join-Path $root 'settings.lock')) {
    $open = Get-Process -Name pythonw -ErrorAction SilentlyContinue |
        Where-Object MainWindowTitle -eq $taskName
    if ($open) { throw 'Close the Codex Alerts window and run the installer again.' }
}
New-Item -ItemType Directory -Path $root -Force | Out-Null
if (-not (Test-Path -LiteralPath $python)) {
    $runtime = Get-Command python.exe -CommandType Application -ErrorAction Stop
    & $runtime.Source -m venv $environment
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the Python environment.' }
}
& $python -m pip install --disable-pip-version-check --no-input -r (Join-Path $PSScriptRoot 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Could not install the app dependencies.' }

Push-Location -LiteralPath $PSScriptRoot
try {
    & $python -c "import sys, codex_quota_alert, interface; from design import artwork, BLUE; app = interface.configure_app(); sys.exit(0 if artwork('pulse', 'white', 64, BLUE).save(sys.argv[1], 'ICO') else 1)" $icon
    if ($LASTEXITCODE -ne 0) { throw 'The application could not initialize.' }
} finally {
    Pop-Location
}

$identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
$action = New-ScheduledTaskAction -Execute $pythonw -Argument ('"{0}" --watch' -f $entry) -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 1)
$options = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
$description = 'Check Codex every 10 minutes, or every minute when a power action is enabled.'
$oldTask = if ($existing) { Export-ScheduledTask -TaskName $taskName -TaskPath '\' }
$backup = Join-Path $root ('rollback-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $backup | Out-Null
$replaced = @()
$registered = $false
try {
    foreach ($file in $files) {
        $source = Join-Path $PSScriptRoot $file
        $destination = Join-Path $root $file
        $staged = Join-Path $root ($file + '.new')
        Copy-Item -LiteralPath $source -Destination $staged -Force
        if (Test-Path -LiteralPath $destination) {
            [IO.File]::Replace($staged, $destination, (Join-Path $backup $file))
        } else {
            [IO.File]::Move($staged, $destination)
        }
        $replaced += $file
    }
    Register-ScheduledTask -TaskName $taskName -TaskPath '\' -Principal $principal -Settings $options -Trigger $trigger -Action $action -Description $description -Force | Out-Null
    $registered = $true
    if ($existing -and $existing.State -eq 'Disabled') {
        Disable-ScheduledTask -TaskName $taskName -TaskPath '\' | Out-Null
    }
    $shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($shortcutPath)
    $shortcut.TargetPath = $pythonw
    $shortcut.Arguments = '"{0}"' -f $entry
    $shortcut.IconLocation = "$icon,0"
    $shortcut.WorkingDirectory = $root
    $shortcut.Description = 'Monitor Codex limits, test Telegram and configure PC power at zero.'
    $shortcut.Save()
} catch {
    foreach ($file in $replaced) {
        $previous = Join-Path $backup $file
        if (Test-Path -LiteralPath $previous) {
            Copy-Item -LiteralPath $previous -Destination (Join-Path $root $file) -Force
        } else {
            Remove-Item -LiteralPath (Join-Path $root $file) -Force
        }
    }
    if ($registered) {
        if ($oldTask) {
            Register-ScheduledTask -TaskName $taskName -TaskPath '\' -Xml $oldTask -Force | Out-Null
        } else {
            Unregister-ScheduledTask -TaskName $taskName -TaskPath '\' -Confirm:$false
        }
    }
    throw
}
foreach ($file in $files) {
    $previous = Join-Path $backup $file
    if (Test-Path -LiteralPath $previous) { Remove-Item -LiteralPath $previous }
}
[IO.Directory]::Delete($backup)
Write-Output "Installed. Open $taskName from the Start menu."
if (-not $NoLaunch) { Start-Process -FilePath $shortcutPath }
