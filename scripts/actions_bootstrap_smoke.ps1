param([Parameter(Mandatory=$true)][string]$Archive)
$ErrorActionPreference='Stop'
if ($env:GITHUB_ACTIONS -ne 'true') { throw 'Hosted runner only' }
$qa=Join-Path $env:RUNNER_TEMP ('yasomi-bootstrap-'+$env:GITHUB_RUN_ID+'-'+$env:GITHUB_RUN_ATTEMPT)
if (Test-Path -LiteralPath $qa) { throw 'Preserve an unexpected existing QA directory' }
New-Item -ItemType Directory -Path $qa | Out-Null
$archiveName=[IO.Path]::GetFileName($Archive)
$checksumLines=@(Get-Content -LiteralPath (Join-Path ([IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($Archive))) 'SHA256SUMS') | Where-Object { $_ -match ('^[0-9a-f]{64}  '+[Regex]::Escape($archiveName)+'$') })
if ($checksumLines.Count -ne 1 -or (Get-FileHash -LiteralPath $Archive -Algorithm SHA256).Hash.ToLowerInvariant() -ne $checksumLines[0].Substring(0,64)) { throw 'Bootstrap archive checksum mismatch' }
$extracted=Join-Path $qa 'extracted'
Expand-Archive -LiteralPath $Archive -DestinationPath $extracted
$manifest=Get-Content -LiteralPath (Join-Path $extracted 'bootstrap-manifest.json') -Raw | ConvertFrom-Json
foreach ($file in $manifest.files) {
    $path=Join-Path $extracted $file.file
    if ((Get-Item -LiteralPath $path).Length -ne $file.bytes -or (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant() -ne $file.sha256) { throw 'Extracted bootstrap inventory mismatch' }
}
New-Item -ItemType Directory -Force bootstrap-qa | Out-Null
$outcomes=@()
foreach ($tool in @('yasomi-install','yasomi-package','yasomi-update')) {
    $stdout=Join-Path $qa ($tool+'.stdout.txt')
    $stderr=Join-Path $qa ($tool+'.stderr.txt')
    $process=Start-Process -FilePath (Join-Path $extracted ($tool+'.exe')) -ArgumentList '--help' -WindowStyle Hidden -RedirectStandardOutput $stdout -RedirectStandardError $stderr -PassThru
    $null=$process.Handle
    try {
        if (!$process.WaitForExit(30000)) { throw 'Owned CLI did not finish its usage request' }
        if ($process.ExitCode -eq 0 -or !(Get-Content -LiteralPath $stderr -Raw).Contains('Usage:')) { throw 'CLI usage contract did not match its implemented fail-closed behavior' }
        $outcomes+=@{tool=$tool;usage_exit=$process.ExitCode;usage_verified=$true}
    } finally { if (!$process.HasExited) { $process.Kill(); $process.WaitForExit() } }
}
foreach ($renderer in @('software','femtovg')) {
    $env:SLINT_BACKEND='winit-'+$renderer
    $snapshot=Join-Path (Resolve-Path bootstrap-qa).Path ('setup-'+$renderer+'.png')
    $process=Start-Process -FilePath (Join-Path $extracted 'yasomi-setup.exe') -ArgumentList '--no-system-fonts','--smoke-test','--snapshot',$snapshot -WindowStyle Hidden -PassThru
    $null=$process.Handle
    try {
        if (!$process.WaitForExit(45000)) { throw 'Owned bootstrap GUI did not finish' }
        if ($process.ExitCode -ne 0 -or !(Test-Path -LiteralPath $snapshot) -or (Get-Item -LiteralPath $snapshot).Length -lt 1000) { throw 'Extracted real bootstrap GUI smoke failed' }
        $outcomes+=@{tool='yasomi-setup';requested_renderer=$renderer;exit_code=$process.ExitCode;snapshot=$snapshot;hardware_gpu_verified=$false}
    } finally { if (!$process.HasExited) { $process.Kill(); $process.WaitForExit() } }
}
$outcomes | ConvertTo-Json -Depth 6 | Set-Content -Encoding utf8 bootstrap-qa/outcomes.json
Copy-Item -LiteralPath (Join-Path $extracted 'bootstrap-manifest.json') -Destination bootstrap-qa/bootstrap-manifest.json
