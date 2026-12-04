"""Package prebuilt clients; never fetch or execute release assets."""
import argparse
import datetime
import hashlib
import json
import pathlib
import re
import shutil
import zipfile
import uuid

def reject_secrets(path: pathlib.Path):
    if path.suffix.lower() in ('.key', '.pem', '.p12', '.pfx', '.jks', '.keystore') or path.name.lower() in ('.env', 'id_rsa', 'id_ed25519') or any(part in ('.git', '.aws') for part in path.parts):
        raise ValueError('Signing keys, credential files and repository metadata must not enter payloads')

def bundle(payload: pathlib.Path, output: pathlib.Path, version: str, platform: str, arch: str):
    if not all(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._+-]{0,100}', value) for value in (version, platform, arch)):
        raise ValueError('Unsafe version or platform identifier')
    if not payload.is_dir() or output.exists():
        raise ValueError('Payload must exist and output must be a new directory')
    if payload.resolve() in output.resolve().parents:
        raise ValueError('Output must not be inside the source payload')
    files = sorted(p for p in payload.rglob('*') if p.is_file())
    if not files:
        raise ValueError('Empty payload')
    entries = []
    for path in files:
        reject_secrets(path.relative_to(payload))
        if path.is_symlink() or path.is_junction() or any(parent.is_symlink() or parent.is_junction() for parent in path.parents):
            raise ValueError('Symlinks are prohibited')
        relative = path.relative_to(payload).as_posix()
        edition = relative.split('/')[0]
        if edition not in ('rust', 'flutter'):
            raise ValueError('Payload must contain rust/ and/or flutter/')
        if path.stat().st_size > 2 * 1024**3:
            raise ValueError('Package file exceeds 2 GiB limit')
        with path.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        entries.append(dict(path=relative, sha256=digest, bytes=path.stat().st_size,
                            edition=edition, executable=path.suffix == '.exe' or not path.suffix))
    output.mkdir(parents=True)
    shutil.copytree(payload, output / 'payload')
    manifest = dict(schema=1, version=version, platform=platform, architecture=arch, files=entries)
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    sbom = {
        'spdxVersion': 'SPDX-2.3', 'dataLicense': 'CC0-1.0', 'SPDXID': 'SPDXRef-DOCUMENT',
        'name': f'Yasomi payload {version} {platform} {arch}',
        'documentNamespace': f'https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/sbom/{uuid.uuid4()}',
        'creationInfo': {'creators': ['Tool: yasomi-bundle-0.1.0'],
                         'created': datetime.datetime.now(datetime.UTC).strftime('%Y-%m-%dT%H:%M:%SZ')},
        'packages': [{'name': 'Yasomi payload', 'SPDXID': 'SPDXRef-Package', 'versionInfo': version,
                      'downloadLocation': 'NOASSERTION', 'filesAnalyzed': False,
                      'licenseConcluded': 'NOASSERTION', 'licenseDeclared': 'NOASSERTION',
                      'copyrightText': 'NOASSERTION'}],
        'files': [{'fileName': entry['path'], 'SPDXID': f'SPDXRef-File-{index}',
                   'checksums': [{'algorithm': 'SHA256', 'checksumValue': entry['sha256']}],
                   'licenseConcluded': 'NOASSERTION', 'copyrightText': 'NOASSERTION'}
                  for index, entry in enumerate(entries)],
        'relationships': [{'spdxElementId': 'SPDXRef-DOCUMENT', 'relationshipType': 'DESCRIBES',
                           'relatedSpdxElement': 'SPDXRef-Package'}] +
                          [{'spdxElementId': 'SPDXRef-Package', 'relationshipType': 'CONTAINS',
                            'relatedSpdxElement': f'SPDXRef-File-{index}'} for index in range(len(entries))]
    }
    (output / 'payload.spdx.json').write_text(json.dumps(sbom, indent=2), encoding='utf-8')
    editions = {entry['edition'] for entry in entries}
    label = next(iter(editions)) if len(editions) == 1 else 'desktop-both'
    archive = output / f'yasomi-{label}-{version}-{platform}-{arch}-unsigned.zip'
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        for path in files:
            z.write(path, path.relative_to(payload).as_posix())
    with archive.open('rb') as stream:
        archive_hash = hashlib.file_digest(stream, 'sha256').hexdigest()
    (output / 'SHA256SUMS').write_text(f'{archive_hash}  {archive.name}\n', encoding='utf-8')
    return manifest

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('payload', type=pathlib.Path)
    parser.add_argument('output', type=pathlib.Path)
    parser.add_argument('--version', required=True)
    parser.add_argument('--platform', required=True, choices=['windows', 'linux', 'android'])
    parser.add_argument('--arch', required=True)
    args = parser.parse_args()
    bundle(args.payload, args.output, args.version, args.platform, args.arch)
