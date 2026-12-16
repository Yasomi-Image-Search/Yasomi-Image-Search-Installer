param([Parameter(Mandatory=$true)][string]$Configuration)
$ErrorActionPreference='Stop'
if ($env:GITHUB_ACTIONS -ne 'true') { throw 'Hosted runner only' }
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -AssemblyName System.Drawing
Add-Type @'
using System; using System.Text; using System.Runtime.InteropServices;
public static class YasomiGuiNative {
 [StructLayout(LayoutKind.Sequential)] public struct Rect { public int Left,Top,Right,Bottom; }
 [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h,out Rect r);
 [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h,IntPtr dc,uint flags);
 [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)] static extern IntPtr CreateFile(string p,uint access,uint share,IntPtr security,uint creation,uint flags,IntPtr template);
 [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)] static extern uint GetFinalPathNameByHandle(IntPtr h,StringBuilder text,uint size,uint flags);
 [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr h);
 public static string Canonical(string path) { var h=CreateFile(path,0,7,IntPtr.Zero,3,0x02000000,IntPtr.Zero); if(h==new IntPtr(-1))throw new InvalidOperationException("Cannot open owned path"); try {var text=new StringBuilder(32768); var n=GetFinalPathNameByHandle(h,text,32768,0); if(n==0||n>=32768)throw new InvalidOperationException("Cannot resolve owned path"); return text.ToString();} finally{CloseHandle(h);} }
}
'@
$settings=Get-Content -LiteralPath $Configuration -Raw | ConvertFrom-Json
$qaRoot=[IO.Path]::GetFullPath($env:YASOMI_GUI_QA_ROOT).TrimEnd('\')+'\'
foreach ($path in @($Configuration,$settings.package,$settings.target)) {
    if (![IO.Path]::GetFullPath($path).StartsWith($qaRoot,[StringComparison]::OrdinalIgnoreCase)) { throw 'GUI QA input escaped its owned temporary directory' }
}
$evidence=Join-Path $env:GITHUB_WORKSPACE 'qa/normal-gui'
if (![IO.Path]::GetFullPath($settings.evidence).Equals([IO.Path]::GetFullPath($evidence),[StringComparison]::OrdinalIgnoreCase)) { throw 'Unexpected GUI evidence destination' }
New-Item -ItemType Directory -Force -Path $evidence | Out-Null
$gui=$null
$windowRoot=$null
$children=@()
$outcome=@{case=$settings.case;action=$settings.action;fixture_payload=$settings.fixture_payload;success=$false;production_signing=$false;progress_samples=@()}
function RefreshRoot {
    $gui.Refresh()
    if ($gui.HasExited) { throw 'Owned installer exited before completing its GUI action' }
    if ($gui.MainWindowHandle -eq 0) { return $false }
    $script:windowRoot=[System.Windows.Automation.AutomationElement]::FromHandle($gui.MainWindowHandle)
    if ($windowRoot.Current.ProcessId -ne $gui.Id) { throw 'UIA root belongs to another process' }
    return $true
}
function FindElement([System.Windows.Automation.ControlType]$Type,[string]$Name,[bool]$Prefix=$false) {
    $condition=[System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::ControlTypeProperty,$Type)
    foreach ($item in $windowRoot.FindAll([System.Windows.Automation.TreeScope]::Descendants,$condition)) {
        if (($Prefix -and $item.Current.Name.StartsWith($Name,[StringComparison]::Ordinal)) -or (!$Prefix -and $item.Current.Name -eq $Name)) { return $item }
    }
    return $null
}
function Toggle([string]$Name,[bool]$Checked) {
    $item=FindElement ([System.Windows.Automation.ControlType]::CheckBox) $Name $true
    if (!$item -or !$item.Current.IsEnabled) { throw "Checkbox unavailable: $Name" }
    $pattern=[System.Windows.Automation.TogglePattern]$item.GetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern)
    $desired=if ($Checked) { [System.Windows.Automation.ToggleState]::On } else { [System.Windows.Automation.ToggleState]::Off }
    if ($pattern.Current.ToggleState -ne $desired) { $pattern.Toggle() }
    $deadline=[DateTime]::UtcNow.AddSeconds(3)
    while ($pattern.Current.ToggleState -ne $desired -and [DateTime]::UtcNow -lt $deadline) { Start-Sleep -Milliseconds 30 }
    if ($pattern.Current.ToggleState -ne $desired) { throw "Checkbox did not change: $Name" }
}
function Click([string]$Name) {
    $item=FindElement ([System.Windows.Automation.ControlType]::Button) $Name
    if (!$item -or !$item.Current.IsEnabled) { throw "Enabled native button unavailable: $Name" }
    ([System.Windows.Automation.InvokePattern]$item.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)).Invoke()
}
function Progress {
    $item=FindElement ([System.Windows.Automation.ControlType]::ProgressBar) 'Installation progress'
    if (!$item) { throw 'Accessible progress indicator unavailable' }
    $pattern=[System.Windows.Automation.RangeValuePattern]$item.GetCurrentPattern([System.Windows.Automation.RangeValuePattern]::Pattern)
    $value=$pattern.Current.Value
    if ($value -lt 0 -or $value -gt 1) { throw 'Progress exceeded its declared range' }
    return $value
}
function SaveEvidence {
    if (!$windowRoot) { return }
    $items=@()
    foreach ($item in $windowRoot.FindAll([System.Windows.Automation.TreeScope]::Descendants,[System.Windows.Automation.Condition]::TrueCondition)) {
        if ($items.Count -ge 1500) { break }
        $items+=@{name=$item.Current.Name;type=$item.Current.ControlType.ProgrammaticName;enabled=$item.Current.IsEnabled}
    }
    ConvertTo-Json -InputObject @($items) -Depth 4 | Set-Content -Encoding utf8 (Join-Path $evidence ($settings.case+'-'+$settings.action+'-uia.json'))
    $outcome.accessible_descendant_count=$items.Count
    $outcome.window_root_name=$windowRoot.Current.Name
    $outcome.window_handle=$gui.MainWindowHandle.ToInt64()
    $rectangle=New-Object YasomiGuiNative+Rect
    if ([YasomiGuiNative]::GetWindowRect($gui.MainWindowHandle,[ref]$rectangle)) {
        $width=$rectangle.Right-$rectangle.Left; $height=$rectangle.Bottom-$rectangle.Top
        $outcome.window_width=$width; $outcome.window_height=$height
        if ($width -gt 0 -and $height -gt 0 -and $width -le 4096 -and $height -le 4096) {
            $bitmap=New-Object Drawing.Bitmap($width,$height)
            $graphics=[Drawing.Graphics]::FromImage($bitmap)
            $dc=$graphics.GetHdc()
            try { $outcome.screenshot_captured=[YasomiGuiNative]::PrintWindow($gui.MainWindowHandle,$dc,2) }
            finally { $graphics.ReleaseHdc($dc); $graphics.Dispose() }
            try { if ($outcome.screenshot_captured) { $bitmap.Save((Join-Path $evidence ($settings.case+'-'+$settings.action+'.png')),[Drawing.Imaging.ImageFormat]::Png) } }
            finally { $bitmap.Dispose() }
        }
    }
}
try {
    $env:SLINT_BACKEND='winit-software'
    $env:YASOMI_GUI_QA_LAUNCH_MARKERS=$settings.launch_markers
    $gui=Start-Process -FilePath (Join-Path $settings.package 'yasomi-setup.exe') -ArgumentList '--destination',('"'+$settings.target+'"') -PassThru -WindowStyle Hidden
    $null=$gui.Handle
    $deadline=[DateTime]::UtcNow.AddSeconds(30)
    $ready=$false
    do {
        if (RefreshRoot) {
            $advanced=FindElement ([System.Windows.Automation.ControlType]::CheckBox) 'Advanced offline package import'
            $actionName=if ($settings.action -eq 'uninstall') { 'Uninstall files' } else { 'Install selected editions' }
            $action=FindElement ([System.Windows.Automation.ControlType]::Button) $actionName
            if ($advanced -and $action -and $action.Current.IsEnabled) { $ready=$true; break }
        }
        Start-Sleep -Milliseconds 100
    } while ([DateTime]::UtcNow -lt $deadline)
    if (!$ready) { throw 'Owned installer accessible action was not ready before the bounded deadline' }
    $advanced=FindElement ([System.Windows.Automation.ControlType]::CheckBox) 'Advanced offline package import'
    $advancedPattern=[System.Windows.Automation.TogglePattern]$advanced.GetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern)
    if ($advancedPattern.Current.ToggleState -ne [System.Windows.Automation.ToggleState]::Off) { throw 'Test must exercise the normal flow, not advanced import' }
    $destination=FindElement ([System.Windows.Automation.ControlType]::Edit) 'Installation directory'
    if (!$destination) { throw 'Named accessible installation-directory input was not exposed' }
    $valuePattern=[System.Windows.Automation.ValuePattern]$destination.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
    if (![IO.Path]::GetFullPath($valuePattern.Current.Value).Equals([IO.Path]::GetFullPath($settings.target),[StringComparison]::OrdinalIgnoreCase)) { throw 'Displayed custom destination does not match' }
    if ($settings.action -eq 'uninstall') {
        Click 'Uninstall files'
        $deadline=[DateTime]::UtcNow.AddSeconds(10)
        while (!(FindElement ([System.Windows.Automation.ControlType]::Text) 'Click Uninstall files again' $true) -and [DateTime]::UtcNow -lt $deadline) { Start-Sleep -Milliseconds 50 }
        if (!(FindElement ([System.Windows.Automation.ControlType]::Text) 'Click Uninstall files again' $true)) { throw 'GUI did not request second-click uninstall confirmation' }
        Click 'Uninstall files'
        $deadline=[DateTime]::UtcNow.AddSeconds(60)
        while ((Test-Path -LiteralPath (Join-Path $settings.target 'yasomi-install.json')) -and [DateTime]::UtcNow -lt $deadline) { Start-Sleep -Milliseconds 100 }
        if (Test-Path -LiteralPath (Join-Path $settings.target 'yasomi-install.json')) { throw 'GUI uninstall did not remove its receipt' }
        $deadline=[DateTime]::UtcNow.AddSeconds(30)
        while (!(FindElement ([System.Windows.Automation.ControlType]::Text) 'Application files removed.' $true) -and [DateTime]::UtcNow -lt $deadline) { Start-Sleep -Milliseconds 50 }
        $status=FindElement ([System.Windows.Automation.ControlType]::Text) 'Application files removed.' $true
        if (!$status) { throw 'GUI uninstall did not finish optional ownership cleanup' }
        $outcome.status=$status.Current.Name
    } elseif ($settings.action -eq 'install') {
        Toggle 'Rust + Slint' ($settings.editions -contains 'rust')
        Toggle 'Flutter' ($settings.editions -contains 'flutter')
        Toggle 'Desktop shortcut' ([bool]$settings.expect_success)
        Toggle 'Start Menu shortcut' ([bool]$settings.expect_success)
        Toggle 'Launch after install' ([bool]$settings.expect_success)
        if ($settings.case -eq 'install') {
            foreach ($edition in $settings.editions) {
                $name=if ($edition -eq 'rust') { 'Yasomi Rust' } else { 'Yasomi Flutter' }
                foreach ($folder in @('Desktop','Programs')) {
                    if (Test-Path -LiteralPath (Join-Path ([Environment]::GetFolderPath($folder)) ($name+'.lnk'))) { throw 'Preserve an unexpected pre-existing user shortcut' }
                }
            }
        }
        foreach ($edition in $settings.editions) {
            $executable=if ($edition -eq 'rust') { 'yasomi-desktop.exe' } else { 'yasomi_desktop.exe' }
            $marker=Join-Path $settings.launch_markers ($executable+'.txt')
            if (Test-Path -LiteralPath $marker) { Remove-Item -LiteralPath $marker }
        }
        $outcome.progress_samples+=Progress
        Click 'Install selected editions'
        $deadline=[DateTime]::UtcNow.AddSeconds(90)
        $status=$null
        do {
            [void](RefreshRoot)
            $outcome.progress_samples+=Progress
            $status=FindElement ([System.Windows.Automation.ControlType]::Text) 'Installation complete.' $true
            if (!$status) { $status=FindElement ([System.Windows.Automation.ControlType]::Text) 'Installation stopped:' $true }
            if ($status) { break }
            Start-Sleep -Milliseconds 50
        } while ([DateTime]::UtcNow -lt $deadline)
        if (!$status) { throw 'Normal GUI install did not reach a terminal status' }
        $outcome.status=$status.Current.Name
        if ($settings.expect_success) {
            if (!$outcome.status.StartsWith('Installation complete.') -or (Progress) -ne 1) { throw 'GUI did not report complete verified progress' }
            $outcome.launched=@()
            foreach ($edition in $settings.editions) {
                $executable=if ($edition -eq 'rust') { 'yasomi-desktop.exe' } else { 'yasomi_desktop.exe' }
                $expected=Join-Path (Join-Path $settings.target $edition) $executable
                if ($settings.fixture_payload) {
                    $marker=Join-Path $settings.launch_markers ($executable+'.txt')
                    $deadline=[DateTime]::UtcNow.AddSeconds(10)
                    while (!(Test-Path -LiteralPath $marker) -and [DateTime]::UtcNow -lt $deadline) { Start-Sleep -Milliseconds 50 }
                    if (!(Test-Path -LiteralPath $marker)) { throw 'GUI did not launch its inert selected fixture' }
                    $outcome.launched+=@{edition=$edition;fixture_marker=$true;pid=[int](Get-Content -LiteralPath $marker -Raw)}
                } else {
                    $deadline=[DateTime]::UtcNow.AddSeconds(30)
                    $record=$null
                    do {
                        $record=Get-CimInstance Win32_Process -Filter ('ParentProcessId = '+$gui.Id) | Where-Object { $_.ExecutablePath -and [YasomiGuiNative]::Canonical($_.ExecutablePath).Equals([YasomiGuiNative]::Canonical($expected),[StringComparison]::OrdinalIgnoreCase) } | Select-Object -First 1
                        if ($record) { break }; Start-Sleep -Milliseconds 100
                    } while ([DateTime]::UtcNow -lt $deadline)
                    if (!$record) { throw 'GUI did not launch the exact installed client process' }
                    $owned=Get-Process -Id $record.ProcessId; $null=$owned.Handle; $children+=,$owned
                    Start-Sleep -Milliseconds 500
                    if ($owned.HasExited) { throw 'GUI-launched client exited immediately' }
                    $outcome.launched+=@{edition=$edition;pid=$owned.Id;owned_process_path_verified=$true;first_paint_verified=$false}
                }
                foreach ($folder in @('Desktop','Programs')) {
                    $name=if ($edition -eq 'rust') { 'Yasomi Rust' } else { 'Yasomi Flutter' }
                    $link=Join-Path ([Environment]::GetFolderPath($folder)) ($name+'.lnk')
                    if (!(Test-Path -LiteralPath $link)) { throw 'GUI shortcut option did not create its link' }
                    $shell=New-Object -ComObject WScript.Shell
                    $actual=$shell.CreateShortcut($link).TargetPath
                    if (![YasomiGuiNative]::Canonical($actual).Equals([YasomiGuiNative]::Canonical($expected),[StringComparison]::OrdinalIgnoreCase)) { throw 'GUI shortcut points outside its selected installed client' }
                }
            }
            if ($settings.fixture_payload) { Start-Sleep -Seconds 3 }
        } elseif (!$outcome.status.StartsWith('Installation stopped:')) { throw 'Invalid/blocked install was not rejected by the normal GUI' }
    } else { throw 'Unknown native GUI action' }
    $expectedLabel=if ($settings.action -eq 'uninstall') { 'No installation found at this location.' } else { 'Installed version: '+$settings.expected_version }
    $deadline=[DateTime]::UtcNow.AddSeconds(15)
    do {
        [void](RefreshRoot)
        $versionLabel=FindElement ([System.Windows.Automation.ControlType]::Text) $expectedLabel
        if ($versionLabel) { break }
        Start-Sleep -Milliseconds 50
    } while ([DateTime]::UtcNow -lt $deadline)
    if (!$versionLabel) { throw 'Installed-version label did not refresh automatically; no manual Detect version action was invoked' }
    $outcome.installed_version_label=$versionLabel.Current.Name
    $outcome.manual_detect_version_invoked=$false
    $outcome.success=$true
} catch {
    $outcome.error=$_.Exception.Message
    $outcome.error_location=$_.InvocationInfo.PositionMessage
    throw
} finally {
    try { if ($windowRoot -and $gui -and !$gui.HasExited) { SaveEvidence } }
    finally {
        $outcome | ConvertTo-Json -Depth 8 | Set-Content -Encoding utf8 (Join-Path $evidence ($settings.case+'-'+$settings.action+'.json'))
        foreach ($owned in $children) { if (!$owned.HasExited) { $owned.Kill(); $owned.WaitForExit() }; $owned.Dispose() }
        if ($gui) { if (!$gui.HasExited) { [void]$gui.CloseMainWindow(); if (!$gui.WaitForExit(10000)) { $gui.Kill(); $gui.WaitForExit() } }; $gui.Dispose() }
    }
}
