param(
    [string]$TestExecutable,
    [string]$Package,
    [ValidateSet('rust','flutter')][string]$Edition,
    [switch]$Child
)
$ErrorActionPreference='Stop'
if ($env:GITHUB_ACTIONS -ne 'true') { throw 'Hosted runner only' }
# Windows PowerShell must not autoload incompatible PowerShell 7 binary modules.
$env:PSModulePath=(Join-Path $PSHOME 'Modules')+';'+(Join-Path $env:ProgramFiles 'WindowsPowerShell\Modules')
if ($Child) {
    $identity=[Security.Principal.WindowsIdentity]::GetCurrent()
    $principal=New-Object Security.Principal.WindowsPrincipal($identity)
    if ($principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'The child token must be a standard user' }
    $profile=(Get-ItemProperty ('HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList\'+$identity.User.Value)).ProfileImagePath
    $env:USERPROFILE=[Environment]::ExpandEnvironmentVariables($profile)
    $env:LOCALAPPDATA=Join-Path $env:USERPROFILE 'AppData\Local'
    $env:APPDATA=Join-Path $env:USERPROFILE 'AppData\Roaming'
    $env:TEMP=Join-Path $env:LOCALAPPDATA 'Temp'
    $env:TMP=$env:TEMP
    foreach ($directory in @($env:TEMP,(Join-Path $env:USERPROFILE 'Desktop'),(Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'))) {
        New-Item -ItemType Directory -Force -Path $directory | Out-Null
    }
    $env:YASOMI_STANDARD_USER_CHILD='1'
    $env:YASOMI_STANDARD_PACKAGE=$Package
    $env:YASOMI_CLIENT_EDITION=$Edition
    & $TestExecutable --ignored --exact standard_user_child_lifecycle --nocapture
    exit $LASTEXITCODE
}
$name='YasomiQa'+[Guid]::NewGuid().ToString('N').Substring(0,8)
$scratch=Join-Path 'C:\Users\Public' ('YasomiQa-'+[Guid]::NewGuid().ToString('N'))
$createdUser=$null
$process=$null
try {
    New-Item -ItemType Directory -Path $scratch | Out-Null
    Copy-Item -LiteralPath $Package -Destination (Join-Path $scratch 'package') -Recurse
    Copy-Item -LiteralPath $TestExecutable -Destination (Join-Path $scratch 'lifecycle.exe')
    Copy-Item -LiteralPath $PSCommandPath -Destination (Join-Path $scratch 'child.ps1')
    # Only public QA payload/code is shared; no credentials or private keys are written.
    & icacls.exe $scratch /grant '*S-1-5-32-545:(OI)(CI)RX' /T | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not grant the standard user read access to public fixtures' }
    $password=ConvertTo-SecureString ('Qa!'+[Guid]::NewGuid().ToString('N')+'9a') -AsPlainText -Force
    $createdUser=New-LocalUser -Name $name -Password $password -AccountNeverExpires
    Add-LocalGroupMember -SID 'S-1-5-32-545' -Member $createdUser
    $credential=New-Object Management.Automation.PSCredential("$env:COMPUTERNAME\$name",$password)
    # Credential logon builds a new environment; forward only the public hosted flag.
    $childCommand='$env:GITHUB_ACTIONS=''true''; & '''+(Join-Path $scratch 'child.ps1')+''' -Child -TestExecutable '''+(Join-Path $scratch 'lifecycle.exe')+''' -Package '''+(Join-Path $scratch 'package')+''' -Edition '+$Edition+'; exit $LASTEXITCODE'
    $arguments='-NoProfile -Command "'+$childCommand+'"'
    $process=Start-Process powershell.exe -Credential $credential -LoadUserProfile -WindowStyle Hidden -ArgumentList $arguments -PassThru -RedirectStandardOutput (Join-Path $scratch 'stdout.txt') -RedirectStandardError (Join-Path $scratch 'stderr.txt')
    $processHandle=$process.Handle
    if (!$process.WaitForExit(120000)) { throw 'Standard-user lifecycle timed out' }
    $process.Refresh()
    Get-Content -LiteralPath (Join-Path $scratch 'stdout.txt')
    Get-Content -LiteralPath (Join-Path $scratch 'stderr.txt')
    if ($null -eq $process.ExitCode -or $process.ExitCode -ne 0) { throw "Standard-user lifecycle failed: $($process.ExitCode)" }
    Write-Output 'Actual non-administrator token: signed install, per-user shortcuts/HKCU, uninstall and preferences passed.'
} finally {
    if ($process -and !$process.HasExited) { $process.Kill(); $process.WaitForExit() }
    if ($createdUser) { Remove-LocalUser -SID $createdUser.SID }
    $resolved=[IO.Path]::GetFullPath($scratch)
    if (!(Split-Path $resolved -Parent).Equals('C:\Users\Public',[StringComparison]::OrdinalIgnoreCase) -or !(Split-Path $resolved -Leaf).StartsWith('YasomiQa-')) { throw 'Unexpected QA scratch path' }
    Remove-Item -LiteralPath $resolved -Recurse -Force
}
