"""Record actual hosted package files; does not publish or assert signing."""
import hashlib
import json
import os
import pathlib
import sys
import datetime
import uuid

if os.environ.get('GITHUB_ACTIONS') != 'true':
    raise SystemExit('This inventory belongs to hosted Actions execution')
root = pathlib.Path(sys.argv[1])
extensions = ('.deb', '.rpm', '.pkg.tar.zst', '.AppImage', '.flatpak', '.msix', '.apk', '.aab', '.zip')
files = []
for path in sorted(root.rglob('*')):
    if not path.is_file() or path.is_symlink() or not path.name.endswith(extensions):
        continue
    if not path.name.startswith(('yasomi-', 'corresponding-')):
        continue
    with path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    if path.name.startswith('corresponding-'):
        kind = 'source'
    elif path.name.endswith('-android-notices.zip'):
        kind = 'compliance'
    else:
        kind = 'package'
    files.append({'file': path.relative_to(root).as_posix(), 'bytes': path.stat().st_size, 'sha256': digest, 'signing': 'unverified', 'kind': kind, 'test_only': 'qa-upgrade' in path.parts or '-debug-' in path.name or '-debug.' in path.name})
result = {'schema': 1, 'production_release': False, 'workflow': f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}", 'assets': files}
(root / 'actions-assets.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
(root / 'SHA256SUMS').write_text(''.join(f"{entry['sha256']}  {entry['file']}\n" for entry in files), encoding='utf-8')
spdx = {
    'spdxVersion': 'SPDX-2.3', 'dataLicense': 'CC0-1.0', 'SPDXID': 'SPDXRef-DOCUMENT',
    'name': 'Yasomi hosted package file inventory',
    'documentNamespace': f'https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/sbom/{uuid.uuid4()}',
    'creationInfo': {'creators': ['Tool: yasomi-actions-package-inventory'], 'created': datetime.datetime.now(datetime.UTC).strftime('%Y-%m-%dT%H:%M:%SZ')},
    'files': [{'fileName': entry['file'], 'SPDXID': f'SPDXRef-File-{index}', 'checksums': [{'algorithm': 'SHA256', 'checksumValue': entry['sha256']}], 'licenseConcluded': 'NOASSERTION', 'copyrightText': 'NOASSERTION'} for index, entry in enumerate(files)],
    'relationships': [{'spdxElementId': 'SPDXRef-DOCUMENT', 'relationshipType': 'DESCRIBES', 'relatedSpdxElement': f'SPDXRef-File-{index}'} for index in range(len(files))],
}
(root / 'candidate-files.spdx.json').write_text(json.dumps(spdx, indent=2), encoding='utf-8')
