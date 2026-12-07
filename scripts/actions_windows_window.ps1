param([Parameter(Mandatory=$true)][string]$Executable)
$ErrorActionPreference='Stop'
if ($env:GITHUB_ACTIONS -ne 'true') { throw 'Hosted runner only' }
$env:SLINT_BACKEND='winit-software'
if ([IO.Path]::GetFileName($Executable) -eq 'yasomi_desktop.exe') {
    $process=Start-Process -FilePath $Executable -ArgumentList '--yasomi-smoke-test' -PassThru -WindowStyle Hidden
    try {
        if (!$process.WaitForExit(60000)) { throw 'Installed Flutter first-frame smoke did not exit' }
        $process.WaitForExit()
        if ($process.ExitCode -ne 0) { throw "Installed Flutter first-frame smoke failed: $($process.ExitCode)" }
        Write-Output 'Installed Flutter initialized its real engine and completed first-frame smoke.'
    } finally {
        $process.Refresh()
        if (!$process.HasExited) { $process.Kill(); $process.WaitForExit() }
        $process.Dispose()
    }
    exit 0
}
$process=Start-Process -FilePath $Executable -PassThru -WindowStyle Hidden
try {
    $deadline=[DateTime]::UtcNow.AddSeconds(30)
    do {
        $process.Refresh()
        if ($process.HasExited) { throw "Installed client exited before window readiness: $($process.ExitCode)" }
        if ($process.MainWindowHandle -ne 0) { break }
        Start-Sleep -Milliseconds 100
    } while ([DateTime]::UtcNow -lt $deadline)
    if ($process.MainWindowHandle -eq 0) { throw 'Installed native window was not created' }
    Start-Sleep -Milliseconds 500
    $process.Refresh()
    if ($process.HasExited) { throw 'Installed client crashed after window creation' }
    Write-Output 'Installed native client created its own window.'
} finally {
    $process.Refresh()
    if (!$process.HasExited) { $process.Kill(); $process.WaitForExit() }
    $process.Dispose()
}
