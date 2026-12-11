$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Drawing, System.Windows.Forms
$out = Join-Path $PWD 'out'
New-Item -ItemType Directory -Force "$out/evidence" | Out-Null
$state = Join-Path ([System.IO.Path]::GetTempPath()) 'activity-updater-s0'
$log = Join-Path $state 'events.log'
$settings = Join-Path $env:APPDATA 'activity-log\config.toml'
$cache = Join-Path $env:LOCALAPPDATA 'activity-log\cache\s0.json'
foreach ($folder in $state, (Split-Path $settings), (Split-Path $cache)) {
    [System.IO.Directory]::CreateDirectory($folder) | Out-Null
}
[System.IO.File]::WriteAllText((Join-Path $state 'fixture'), 's0-persistence-marker')
[System.IO.File]::WriteAllText($settings, 'fixture-setting')
[System.IO.File]::WriteAllText($cache, 'fixture-cache')
cmdkey.exe /generic:activity-log/config-key /user:s0-fixture /pass:disposable-test-only
$before = (Get-FileHash -LiteralPath $settings).Hash, (Get-FileHash -LiteralPath $cache).Hash
$exe = Join-Path $env:LOCALAPPDATA 'Activity Log Update Test/activity-log-update-test.exe'

function Wait-Lines($pattern, $count = 1) {
    for ($i = 0; $i -lt 100; $i++) {
        if (Test-Path $log) {
            $matchingLines = @(Get-Content -LiteralPath $log | Where-Object { $_ -match $pattern })
            if ($matchingLines.Count -ge $count) { return }
        }
        Start-Sleep -Milliseconds 500
    }
    throw "Timeout waiting for $pattern ($count)"
}
function Send-Command($mode) {
    $next = Join-Path $state 'next'
    [System.IO.File]::WriteAllText($next, $mode)
    [System.IO.File]::Move($next, (Join-Path $state 'command'))
}
function Get-Dialog {
    $root = [System.Windows.Automation.AutomationElement]::RootElement
    $condition = [System.Windows.Automation.PropertyCondition]::new(
        [System.Windows.Automation.AutomationElement]::NameProperty, 'Update Activity Log')
    for ($i = 0; $i -lt 60; $i++) {
        $dialog = $root.FindFirst([System.Windows.Automation.TreeScope]::Children, $condition)
        if ($dialog) { return $dialog }
        Start-Sleep -Milliseconds 300
    }
    throw "Native confirmation window is inaccessible in session $((Get-Process -Id $PID).SessionId)"
}
function Click-Button($name) {
    $dialog = Get-Dialog
    $condition = [System.Windows.Automation.PropertyCondition]::new(
        [System.Windows.Automation.AutomationElement]::NameProperty, $name)
    $button = $dialog.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $condition)
    if (!$button) { throw "Button missing: $name" }
    $button.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
}

try {
    gh release download v1.0.0 -R wiwiwi-inc-tm/activity-log-update-test -p 's0-1.0.0-setup.exe' -D "$out"
    if ($LASTEXITCODE) { throw 'Download failed' }
    $installer = Start-Process "$out/s0-1.0.0-setup.exe" -ArgumentList '/S' -Wait -PassThru
    if ($installer.ExitCode) { throw "Initial install exited $($installer.ExitCode)" }
    $old = Start-Process $exe -PassThru
    Wait-Lines '^1\.0\.0 .*started.*Some\(Nsis\)'
    Send-Command bad
    Wait-Lines '^1\.0\.0 .*failed.*(Minisign|Signature)'
    if ($old.HasExited) { throw 'Original exited after bad signature' }

    Send-Command dialog
    Click-Button 'Not now'
    Wait-Lines '^1\.0\.0 .*declined'
    if ($old.HasExited) { throw 'Original exited after declined consent' }

    Send-Command dialog
    Click-Button 'Update and restart'
    for ($i = 0; $i -lt 140; $i++) {
        $update = Get-CimInstance Win32_Process -Filter "Name LIKE '%setup%.exe'" |
            Where-Object { $_.CommandLine -match '/UPDATE' } | Select-Object -First 1
        if ($update) {
            $update.CommandLine | Tee-Object "$out/evidence/installer-command.txt"
            if ($update.CommandLine -notmatch '/P /UPDATE /R') { throw 'Wrong installer arguments' }
            $screen = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
            $image = [System.Drawing.Bitmap]::new($screen.Width, $screen.Height)
            $graphics = [System.Drawing.Graphics]::FromImage($image)
            $graphics.CopyFromScreen($screen.Location, [System.Drawing.Point]::Empty, $screen.Size)
            $image.Save("$out/evidence/installer.png")
            $graphics.Dispose()
            $image.Dispose()
            break
        }
        if ((Test-Path $log) -and (Select-String -Pattern '^1\.0\.1 .*started' -LiteralPath $log)) { break }
        Start-Sleep -Milliseconds 150
    }
    Wait-Lines '^1\.0\.1 .*started.*fixture="s0-persistence-marker"'
    if ($before[0] -ne (Get-FileHash -LiteralPath $settings).Hash -or $before[1] -ne (Get-FileHash -LiteralPath $cache).Hash) {
        throw 'User data changed'
    }
    $credential = cmdkey.exe /list:activity-log/config-key | Out-String
    if ($credential -notmatch 's0-fixture') { throw 'User credential is missing' }
    "Settings/cache hashes preserved, and cmdkey still finds the test credential." |
        Set-Content "$out/evidence/persistence.txt"
} finally {
    if (Test-Path $log) {
        Get-Content $log
        Copy-Item $log "$out/evidence/events.log"
    }
}
