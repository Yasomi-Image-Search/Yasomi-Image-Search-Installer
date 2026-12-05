"""Hosted-runner acquisition of official AppImage tools with release SHA-256."""
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import urllib.request

if os.environ.get('GITHUB_ACTIONS') != 'true':
    raise SystemExit('Run this acquisition only on GitHub Actions')
output = pathlib.Path(sys.argv[1])
records = []
for repository, filename in [('appimagetool', 'appimagetool-x86_64.AppImage'), ('type2-runtime', 'runtime-x86_64')]:
    release = json.loads(subprocess.check_output(['gh', 'api', f'repos/AppImage/{repository}/releases/latest']))
    assets = [asset for asset in release['assets'] if asset['name'] == filename]
    if len(assets) != 1:
        raise ValueError('Missing or ambiguous official AppImage asset')
    asset = assets[0]
    digest = asset.get('digest', '')
    if not digest.startswith('sha256:') or len(digest) != 71:
        raise ValueError('Official release must supply a SHA-256 digest')
    url = asset['browser_download_url']
    if not url.startswith(f'https://github.com/AppImage/{repository}/releases/download/'):
        raise ValueError('Unexpected official release authority')
    path = output / filename
    hasher = hashlib.sha256()
    count = 0
    with urllib.request.urlopen(url, timeout=60) as response, path.open('xb') as stream:
        while chunk := response.read(1024 * 1024):
            count += len(chunk)
            if count > 128 * 1024 * 1024:
                raise ValueError('AppImage tool exceeds acquisition limit')
            hasher.update(chunk)
            stream.write(chunk)
    if hasher.hexdigest() != digest[7:]:
        path.unlink()
        raise ValueError('Official AppImage tool digest mismatch')
    path.chmod(0o755)
    records.append({'repository': f'AppImage/{repository}', 'release': release['tag_name'], 'file': filename, 'bytes': count, 'sha256': hasher.hexdigest()})
(output / 'tool-provenance.json').write_text(json.dumps(records, indent=2), encoding='utf-8')
