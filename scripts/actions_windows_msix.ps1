param([Parameter(Mandatory=$true)][string]$UnsignedPackage,[Parameter(Mandatory=$true)][string]$Edition)
$ErrorActionPreference='Stop'
if ($env:GITHUB_ACTIONS -ne 'true') { throw 'Hosted runner only' }
$tool=Get-ChildItem "${env:ProgramFiles(x86)}/Windows Kits/10/bin/*/x64/signtool.exe" | Sort-Object FullName -Descending | Select-Object -First 1
if (!$tool) { throw 'Windows SDK SignTool is required' }
$scratch=Join-Path $env:RUNNER_TEMP ('yasomi-msix-'+[Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $scratch | Out-Null
$signed=Join-Path $scratch 'ci-only-signed.msix'
Copy-Item -LiteralPath $UnsignedPackage -Destination $signed
$certificate=$null
$installed=$null
try {
    # This ephemeral test-only key stays in this disposable runner's key store.
    # No PFX/private key is exported and the published candidate stays unsigned.
    $certificate=New-SelfSignedCertificate -Subject 'CN=Yasomi Development' -Type CodeSigningCert -CertStoreLocation Cert:\CurrentUser\My -NotAfter ([DateTime]::UtcNow.AddDays(1))
    $publicCertificate=Join-Path $scratch 'ci-only-public.cer'
    Export-Certificate -Cert $certificate -FilePath $publicCertificate | Out-Null
    Import-Certificate -FilePath $publicCertificate -CertStoreLocation Cert:\LocalMachine\TrustedPeople | Out-Null
    & $tool.FullName sign /fd SHA256 /sha1 $certificate.Thumbprint /s My $signed
    if ($LASTEXITCODE -ne 0) { throw 'CI-only MSIX signing failed' }
    & $tool.FullName verify /pa $signed
    if ($LASTEXITCODE -ne 0) { throw 'CI-only MSIX signature did not verify' }
    $identity='Yasomi.ImageSearch.'+[Globalization.CultureInfo]::InvariantCulture.TextInfo.ToTitleCase($Edition)
    if (Get-AppxPackage -Name $identity) { throw 'Preserve an unexpected pre-existing package identity' }
    Add-AppxPackage -Path $signed
    $installed=Get-AppxPackage -Name $identity
    if (!$installed) { throw 'Signed test MSIX did not register its identity' }
    Remove-AppxPackage -Package $installed.PackageFullName
    if (Get-AppxPackage -Name $identity) { throw 'MSIX removal did not complete' }
    $installed=$null
    Write-Output 'Ephemeral test-only MSIX signature, OS install and removal passed; distribution candidate remains unsigned.'
} finally {
    if ($installed) { Remove-AppxPackage -Package $installed.PackageFullName -ErrorAction SilentlyContinue }
    if ($certificate) {
        Remove-Item -LiteralPath ("Cert:\LocalMachine\TrustedPeople\"+$certificate.Thumbprint) -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath ("Cert:\CurrentUser\My\"+$certificate.Thumbprint) -DeleteKey -ErrorAction SilentlyContinue
    }
    # Scratch contains only our copied package and public certificate.
    $resolved=[IO.Path]::GetFullPath($scratch)
    $temporary=[IO.Path]::GetFullPath($env:RUNNER_TEMP).TrimEnd('\')+'\'
    if (!$resolved.StartsWith($temporary,[StringComparison]::OrdinalIgnoreCase)) { throw 'Unexpected MSIX scratch path' }
    Remove-Item -LiteralPath $resolved -Recurse -Force
}
