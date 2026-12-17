param([string]$ClientBundle,[ValidateSet('rust','flutter','both')][string]$ClientEdition,[string]$ClientOrigin)
$ErrorActionPreference='Stop'
if ($env:GITHUB_ACTIONS -ne 'true') { throw 'Hosted runner only' }
if ($env:YASOMI_RELEASE_PUBLIC_KEY) { throw 'Preserve an unexpected configured publisher build environment' }
if ($ClientBundle -and (!$ClientEdition -or !$ClientOrigin)) { throw 'An exact client payload requires edition and source provenance' }
$original=(Resolve-Path target/release/yasomi-setup.exe).Path
$originalHash=(Get-FileHash -LiteralPath $original -Algorithm SHA256).Hash.ToLowerInvariant()
if ($ClientBundle -and (Get-FileHash -LiteralPath (Join-Path $ClientBundle 'yasomi-setup.exe') -Algorithm SHA256).Hash.ToLowerInvariant() -ne $originalHash) { throw 'Collected embedded GUI differs from the original build' }
New-Item -ItemType Directory -Force qa/normal-gui | Out-Null
cargo test --locked --test normal_gui_windows prepare_normal_gui_anchor -- --ignored --exact --nocapture
if ($LASTEXITCODE -ne 0) { throw 'Cannot prepare ephemeral runner-only GUI trust' }
# The preceding test writes public-only GITHUB_ENV values for subsequent steps.
# Read those exact names here because the current step has not reloaded GITHUB_ENV.
$rootName='yasomi-normal-gui-'+$env:GITHUB_RUN_ID+'-'+$env:GITHUB_RUN_ATTEMPT
$root=Join-Path $env:RUNNER_TEMP $rootName
if (!(Test-Path -LiteralPath (Join-Path $root 'owned-marker')) -or (Get-Content -LiteralPath (Join-Path $root 'owned-marker') -Raw) -ne $rootName -or ((Get-Item -LiteralPath $root).Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Unexpected GUI fixture ownership' }
$env:YASOMI_GUI_QA_ROOT=$root
$publicLine=Get-Content -LiteralPath $env:GITHUB_ENV | Where-Object { $_ -match '^YASOMI_GUI_QA_PUBLIC_KEY=[0-9a-f]{64}$' } | Select-Object -Last 1
if (!$publicLine) { throw 'Missing ephemeral public test anchor' }
$env:YASOMI_GUI_QA_PUBLIC_KEY=$publicLine.Split('=',2)[1]
$saved=Join-Path $root 'original-unset-trust-setup.exe'
Copy-Item -LiteralPath $original -Destination $saved
$evidence=@{production_signing=$false;original_build_key_environment_empty=$true;original_sha256=$originalHash;restored=$false;private_key_removed=$false}
try {
    $env:YASOMI_RELEASE_PUBLIC_KEY=$env:YASOMI_GUI_QA_PUBLIC_KEY
    cargo build --locked --release --bin yasomi-setup
    if ($LASTEXITCODE -ne 0) { throw 'CI-only public-anchor GUI build failed' }
    Copy-Item -LiteralPath $original -Destination (Join-Path $root 'configured-test-setup.exe')
    Remove-Item Env:YASOMI_RELEASE_PUBLIC_KEY
    if ($ClientBundle) {
        $env:YASOMI_GUI_QA_CLIENT_BUNDLE=(Resolve-Path $ClientBundle).Path
        $env:YASOMI_GUI_QA_CLIENT_EDITION=$ClientEdition
        $env:YASOMI_GUI_QA_CLIENT_ORIGIN=(Resolve-Path $ClientOrigin).Path
    }
    cargo test --locked --test normal_gui_windows normal_gui_install_upgrade_and_failure_preservation -- --ignored --exact --nocapture
    if ($LASTEXITCODE -ne 0) { throw 'Normal GUI fixture/client lifecycle failed; preserve original attempt evidence' }
} finally {
    Remove-Item Env:YASOMI_RELEASE_PUBLIC_KEY -ErrorAction SilentlyContinue
    Copy-Item -LiteralPath $saved -Destination $original -Force
    $restoredHash=(Get-FileHash -LiteralPath $original -Algorithm SHA256).Hash.ToLowerInvariant()
    $evidence.restored_sha256=$restoredHash
    $evidence.restored=($restoredHash -eq $originalHash)
    $privateFile=Join-Path $root 'ephemeral.key'
    if (Test-Path -LiteralPath $privateFile) { Remove-Item -LiteralPath $privateFile }
    $evidence.private_key_removed=!(Test-Path -LiteralPath $privateFile)
    $receipt=Join-Path $root 'installed target with spaces/yasomi-install.json'
    if (Test-Path -LiteralPath $receipt) {
        & target/release/yasomi-install.exe uninstall (Join-Path $root 'installed target with spaces') --confirm
    }
    foreach ($name in @('YASOMI_GUI_QA_CLIENT_BUNDLE','YASOMI_GUI_QA_CLIENT_EDITION','YASOMI_GUI_QA_CLIENT_ORIGIN')) { Remove-Item -LiteralPath ('Env:'+ $name) -ErrorAction SilentlyContinue }
    $evidence | ConvertTo-Json | Set-Content -Encoding utf8 qa/normal-gui/original-executable-restoration.json
    if (!$evidence.restored -or !$evidence.private_key_removed) { throw 'Original GUI restoration or ephemeral key cleanup failed' }
}
