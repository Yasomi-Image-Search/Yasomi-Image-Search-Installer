param([Parameter(Mandatory=$true)][string]$Executable,[Parameter(Mandatory=$true)][string]$Target,[Parameter(Mandatory=$true)][string]$ShortcutName)
$ErrorActionPreference='Stop'
if ($env:GITHUB_ACTIONS -ne 'true') { throw 'Hosted runner only' }
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$env:SLINT_BACKEND='winit-software'
$original=Start-Process -FilePath $Executable -ArgumentList '--uninstall',('"'+$Target+'"') -PassThru -WindowStyle Hidden
$helper=$null
try {
    if (!$original.WaitForExit(15000)) { throw 'Installed uninstaller did not relaunch its temporary copy' }
    $deadline=[DateTime]::UtcNow.AddSeconds(30)
    do {
        $helper=Get-Process -Name "yasomi-uninstall-$($original.Id)-*" -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1
        if ($helper) { break }
        Start-Sleep -Milliseconds 100
    } while ([DateTime]::UtcNow -lt $deadline)
    if (!$helper) { throw 'Owned temporary uninstaller window was not found' }
    $temporaryExecutable=$helper.Path
    for ($click=0; $click -lt 2; $click++) {
        $name=[System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::NameProperty,'Uninstall files')
        $kind=[System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::ControlTypeProperty,[System.Windows.Automation.ControlType]::Button)
        $deadline=[DateTime]::UtcNow.AddSeconds(15)
        $button=$null
        do {
            $helper.Refresh()
            if ($helper.HasExited) { throw 'Owned temporary uninstaller exited before its accessible button was ready' }
            $root=[System.Windows.Automation.AutomationElement]::FromHandle($helper.MainWindowHandle)
            if ($root.Current.ProcessId -ne $helper.Id) { throw 'UIA root belongs to another process' }
            $button=$root.FindFirst([System.Windows.Automation.TreeScope]::Descendants,[System.Windows.Automation.AndCondition]::new($name,$kind))
            if ($button -and $button.Current.IsEnabled) { break }
            Start-Sleep -Milliseconds 100
        } while ([DateTime]::UtcNow -lt $deadline)
        if (!$button -or !$button.Current.IsEnabled) { throw 'Enabled native uninstall button was not exposed to UIA' }
        ([System.Windows.Automation.InvokePattern]$button.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)).Invoke()
        Start-Sleep -Milliseconds 500
    }
    $deadline=[DateTime]::UtcNow.AddSeconds(60)
    while ((Test-Path -LiteralPath $Executable) -and [DateTime]::UtcNow -lt $deadline) { Start-Sleep -Milliseconds 100 }
    if (Test-Path -LiteralPath $Executable) { throw 'GUI uninstall did not remove the manifest-owned installed copy' }
    $deadline=[DateTime]::UtcNow.AddSeconds(30)
    do {
        $links=@('Desktop','Programs') | ForEach-Object { Join-Path ([Environment]::GetFolderPath($_)) ($ShortcutName+'.lnk') }
        $remainingLinks=@($links | Where-Object { Test-Path -LiteralPath $_ })
        $registration=@(Get-ChildItem HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall -ErrorAction SilentlyContinue | Get-ItemProperty | Where-Object { $_.DisplayName -like 'Yasomi*' -and $_.InstallLocation -eq $Target })
        if ($remainingLinks.Count -eq 0 -and $registration.Count -eq 0) { break }
        Start-Sleep -Milliseconds 200
    } while ([DateTime]::UtcNow -lt $deadline)
    if ($remainingLinks.Count -ne 0 -or $registration.Count -ne 0) { throw 'GUI uninstall left owned shortcuts or its per-user registration' }
    [void]$helper.CloseMainWindow()
    if (!$helper.WaitForExit(15000)) { throw 'Temporary uninstaller did not close' }
    $deadline=[DateTime]::UtcNow.AddSeconds(20)
    while ((Test-Path -LiteralPath $temporaryExecutable) -and [DateTime]::UtcNow -lt $deadline) { Start-Sleep -Milliseconds 100 }
    if (Test-Path -LiteralPath $temporaryExecutable) { throw 'Temporary uninstaller cleanup did not complete' }
    Write-Output 'Real two-click GUI self-uninstall and temporary-copy cleanup passed.'
} finally {
    foreach ($owned in @($original,$helper)) {
        if ($owned) { $owned.Refresh(); if (!$owned.HasExited) { $owned.Kill(); $owned.WaitForExit() }; $owned.Dispose() }
    }
}
