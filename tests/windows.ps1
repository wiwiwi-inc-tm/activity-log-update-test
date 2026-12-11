$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing, System.Windows.Forms
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class SpikeWindow {
    [StructLayout(LayoutKind.Sequential)]
    public struct Rect { public int Left, Top, Right, Bottom; }
    [DllImport("user32.dll")]
    public static extern bool GetWindowRect(IntPtr window, out Rect bounds);
    [DllImport("user32.dll")]
    public static extern bool PrintWindow(IntPtr window, IntPtr deviceContext, uint flags);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    public static extern IntPtr FindWindow(string className, string title);
    [DllImport("user32.dll")]
    public static extern uint GetWindowThreadProcessId(IntPtr window, out uint pid);
    [DllImport("user32.dll")]
    public static extern bool PostMessage(IntPtr window, uint message, UIntPtr wParam, IntPtr lParam);
}
"@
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
function Save-Window($window, $path) {
    if ($window -eq [IntPtr]::Zero) { return $false }
    $bounds = New-Object SpikeWindow+Rect
    if (![SpikeWindow]::GetWindowRect($window, [ref]$bounds)) { return $false }
    $width = $bounds.Right - $bounds.Left
    $height = $bounds.Bottom - $bounds.Top
    if ($width -le 0 -or $height -le 0) { return $false }
    $image = [System.Drawing.Bitmap]::new($width, $height)
    $graphics = [System.Drawing.Graphics]::FromImage($image)
    try {
        $device = $graphics.GetHdc()
        try {
            $printed = [SpikeWindow]::PrintWindow($window, $device, 2)
        } finally {
            $graphics.ReleaseHdc($device)
        }
        if ($printed) {
            $image.Save($path, [System.Drawing.Imaging.ImageFormat]::Png)
        }
        return $printed
    } finally {
        $graphics.Dispose()
        $image.Dispose()
    }
}
function Click-Button($name, $id, $appPid) {
    for ($i = 0; $i -lt 100; $i++) {
        $dialog = [SpikeWindow]::FindWindow([NullString]::Value, 'Update Activity Log')
        if ($dialog -ne [IntPtr]::Zero) {
            [uint32]$owner = 0
            [void][SpikeWindow]::GetWindowThreadProcessId($dialog, [ref]$owner)
            if ($owner -ne $appPid) { throw "Confirmation belongs to unexpected PID $owner" }
            [void](Save-Window $dialog "$out/evidence/confirmation-$id.png")
            # The rfd 0.18 Windows backend defines IDs 1000 and 1001 for
            # OkCancelCustom. TDM_CLICK_BUTTON invokes that native control.
            if (![SpikeWindow]::PostMessage($dialog, 1126, [UIntPtr]::new([uint32]$id), [IntPtr]::Zero)) {
                throw "Failed to activate $name"
            }
            Write-Output "Activated native button '$name' (ID $id) in PID $owner"
            return
        }
        Start-Sleep -Milliseconds 250
    }
    throw "Native confirmation window is inaccessible in session $((Get-Process -Id $PID).SessionId)"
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
    $nativeConsent = $true
    try {
        Click-Button 'Not now' 1001 $old.Id
    } catch {
        $nativeConsent = $false
        "Native consent unavailable: $_" | Tee-Object "$out/evidence/consent.txt"
    }
    if ($nativeConsent) {
        Wait-Lines '^1\.0\.0 .*declined'
        if ($old.HasExited) { throw 'Original exited after declined consent' }
        Send-Command dialog
        Click-Button 'Update and restart' 1000 $old.Id
    } else {
        # The signature refusal already ran. Exercise the real installer even on
        # a runner whose desktop can't deliver the confirmation action.
        Stop-Process -Id $old.Id
        [void]$old.WaitForExit(5000)
        $old = Start-Process $exe -PassThru
        Wait-Lines '^1\.0\.0 .*started.*Some\(Nsis\)' 2
        Send-Command install
    }
    $recorded = $false
    $captured = $false
    for ($i = 0; $i -lt 500; $i++) {
        $setup = Get-Process -Name 'Activity Log Update Test-1.0.1-installer' -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if ($setup) {
            if (!$captured) {
                $captured = Save-Window $setup.MainWindowHandle "$out/evidence/installer.png"
                if ($captured) { Write-Output "Captured NSIS window '$($setup.MainWindowTitle)'" }
            }
            if (!$recorded) {
                $update = Get-CimInstance Win32_Process -Filter "ProcessId=$($setup.Id)"
                if ($update.CommandLine) {
                    $update.CommandLine | Tee-Object "$out/evidence/installer-command.txt"
                    if ($update.CommandLine -notmatch '/P /UPDATE /R') { throw 'Wrong installer arguments' }
                    $recorded = $true
                }
            }
            if ($captured -and $recorded) { break }
        }
        if ((Test-Path $log) -and (Select-String -Pattern '^1\.0\.1 .*started' -LiteralPath $log)) { break }
        Start-Sleep -Milliseconds 35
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
