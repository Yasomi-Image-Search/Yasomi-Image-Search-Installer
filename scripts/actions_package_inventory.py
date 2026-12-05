"""Record actual hosted package files; does not publish or assert signing."""
import hashlib
import json
import os
import pathlib
import sys

if os.environ.get('GITHUB_ACTIONS') != 'true':
    raise SystemExit('This inventory belongs to hosted Actions execution')
root = pathlib.Path(sys.argv[1])
extensions = ('.deb', '.rpm', '.pkg.tar.zst', '.AppImage', '.flatpak', '.msix', '.apk', '.aab', '.zip')
files = []
for path in sorted(root.rglob('*')):
    if not path.is_file() or path.is_symlink() or not path.name.endswith(extensions):
        continue
    with path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    files.append({'file': path.relative_to(root).as_posix(), 'bytes': path.stat().st_size, 'sha256': digest, 'signing': 'unverified', 'test_only': 'qa-upgrade' in path.parts})
result = {'schema': 1, 'production_release': False, 'workflow': f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}", 'assets': files}
(root / 'actions-assets.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
(root / 'SHA256SUMS').write_text(''.join(f"{entry['sha256']}  {entry['file']}\n" for entry in files), encoding='utf-8')
