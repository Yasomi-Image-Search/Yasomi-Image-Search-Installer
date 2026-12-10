"""Hosted Android signature evidence. Unsigned development output is not trust."""
import json
import os
import pathlib
import re
import subprocess
import sys
import zipfile
from android_signing_state import apk_state

if os.environ.get('GITHUB_ACTIONS') != 'true':
    raise SystemExit('Run signature inspection only on GitHub Actions')
root = pathlib.Path(sys.argv[1])
sdk = pathlib.Path(os.environ['ANDROID_HOME']) / 'build-tools'
tools = sorted(sdk.glob('*/apksigner'))
if not tools:
    raise RuntimeError('Android SDK apksigner must be installed on the runner')
expected = os.environ.get('YASOMI_ANDROID_CERT_SHA256', '').replace(':', '').lower()
if expected and not re.fullmatch('[0-9a-f]{64}', expected):
    raise ValueError('Configured public Android certificate fingerprint is malformed')
evidence = []
for path in sorted(root.glob('*')):
    if path.suffix not in ('.apk', '.aab'):
        continue
    with zipfile.ZipFile(path) as archive:
        jar_signatures = [name for name in archive.namelist() if name.startswith('META-INF/') and name.upper().endswith(('.RSA', '.DSA', '.EC', '.SF'))]
    result = {'file': path.name, 'jar_signature_entries': jar_signatures, 'publisher_trust': 'unconfigured' if not expected else 'configured'}
    if path.suffix == '.apk':
        inspection = subprocess.run([str(tools[-1]), 'verify', '--verbose', '--print-certs', str(path)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        result['apk_signature_verified'] = inspection.returncode == 0
        result['apksigner_exit'] = inspection.returncode
        result['signature_state'] = apk_state(path, inspection.returncode == 0, inspection.stdout)
        if result['signature_state'] == 'invalid-signature':
            raise ValueError('APK has a signature block but cryptographic verification failed')
        fingerprints = re.findall(r'certificate SHA-256 digest:\s*([0-9a-fA-F]+)', inspection.stdout)
        result['certificate_sha256'] = fingerprints
        (root / f'{path.name}.apksigner.txt').write_text(inspection.stdout, encoding='utf-8')
        if expected and (inspection.returncode or expected not in [f.lower() for f in fingerprints]):
            raise ValueError('APK does not match the provisioned publisher certificate')
    else:
        inspection = subprocess.run(['jarsigner', '-verify', '-strict', '-certs', str(path)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        certificate = subprocess.run(['keytool', '-J-Duser.language=en', '-J-Duser.country=US', '-printcert', '-jarfile', str(path)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        fingerprints = [value.replace(':', '').lower() for value in re.findall(r'SHA256:\s*([0-9a-fA-F:]+)', certificate.stdout)]
        result['aab_strict_jar_verified'] = inspection.returncode == 0 and bool(jar_signatures)
        result['signature_state'] = 'unsigned' if not jar_signatures else 'signed-strictly-verified' if result['aab_strict_jar_verified'] else 'jar-signature-present-untrusted-or-invalid'
        result['jarsigner_exit'] = inspection.returncode
        result['certificate_sha256'] = fingerprints
        (root / f'{path.name}.jarsigner.txt').write_text(inspection.stdout, encoding='utf-8')
        if expected and (not result['aab_strict_jar_verified'] or expected not in fingerprints):
            raise ValueError('AAB strict JAR verification or provisioned publisher certificate check failed')
    evidence.append(result)
(root / 'signing-evidence.json').write_text(json.dumps({'production_release': False, 'assets': evidence}, indent=2), encoding='utf-8')
manifest_path = root / 'release-manifest.json'
if manifest_path.exists():
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    by_file = {entry['file']: entry for entry in evidence}
    for asset in manifest['assets']:
        inspection = by_file[asset['file']]
        asset['signing_status'] = inspection['signature_state']
        asset['certificate_sha256'] = inspection['certificate_sha256']
        asset['publisher_trust'] = inspection['publisher_trust']
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding='utf-8')
