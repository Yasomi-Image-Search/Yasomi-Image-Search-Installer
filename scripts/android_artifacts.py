"""Inventory verified CI Android build outputs without bypassing OS installation.

This validates archive structure and native-library presence, not APK signing identity
or on-device behavior. Production signing verification remains a separate release gate.
"""
import argparse
import datetime
import hashlib
import json
import pathlib
import re
import shutil
import zipfile
import uuid
from bundle import reject_secrets

ABIS = {'armeabi-v7a', 'arm64-v8a', 'x86_64', 'x86'}
ELF_ABIS = {'armeabi-v7a': (1, 40), 'arm64-v8a': (2, 183), 'x86_64': (2, 62), 'x86': (1, 3)}
RUST_TARGETS = {'armeabi-v7a': 'armv7-linux-androideabi', 'arm64-v8a': 'aarch64-linux-android',
                'x86_64': 'x86_64-linux-android', 'x86': 'i686-linux-android'}


def inspect(path: pathlib.Path):
    if path.suffix not in ('.apk', '.aab') or path.is_symlink() or path.is_junction() or not path.is_file():
        raise ValueError('Only regular APK or AAB build artifacts are accepted')
    if path.stat().st_size > 2 * 1024**3:
        raise ValueError('Android artifact exceeds the 2 GiB limit')
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        names = {entry.filename for entry in entries}
        if len(entries) > 100_000 or len(names) != len(entries):
            raise ValueError('Invalid or excessively large archive directory')
        for name in names:
            p = pathlib.PurePosixPath(name)
            reject_secrets(p)
            if p.is_absolute() or '..' in p.parts or '\\' in name or ':' in name:
                raise ValueError('Unsafe archive entry')
        manifest = 'AndroidManifest.xml' if path.suffix == '.apk' else 'base/manifest/AndroidManifest.xml'
        if manifest not in names:
            raise ValueError('Android package manifest missing')
        prefix = 'lib/' if path.suffix == '.apk' else 'base/lib/'
        abis = sorted({parts[0] for name in names if name.startswith(prefix)
                       and name.endswith('.so') and len(parts := name[len(prefix):].split('/')) == 2})
        if not abis or not set(abis).issubset(ABIS):
            raise ValueError('Missing or unsupported Android ABI')
        for abi in abis:
            for library in ('libyasomi_native.so', 'libflutter.so', 'libapp.so'):
                name = f'{prefix}{abi}/{library}'
                if name not in names:
                    raise ValueError(f'Incomplete Android ABI: {abi}/{library}')
                with archive.open(name) as stream:
                    header = stream.read(20)
                elf_class, machine = ELF_ABIS[abi]
                if len(header) != 20 or header[:4] != b'\x7fELF' or header[4] != elf_class or header[5] != 1 or int.from_bytes(header[18:20], 'little') != machine:
                    raise ValueError(f'Native library architecture mismatch: {abi}/{library}')
    with path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    return {'sha256': digest, 'bytes': path.stat().st_size, 'abis': abis,
            'format': path.suffix[1:], 'signing_status': 'unverified'}


def cargo_targets(source: pathlib.Path):
    abis = set()
    for path in source.rglob('*'):
        if path.suffix in ('.apk', '.aab'):
            abis.update(inspect(path)['abis'])
    if not abis:
        raise ValueError('No verified Android ABI outputs')
    return [RUST_TARGETS[abi] for abi in sorted(abis)]


def package(source: pathlib.Path, output: pathlib.Path, version: str):
    if not re.fullmatch(r'\d+\.\d+\.\d+(?:-[0-9A-Za-z.]+)?', version):
        raise ValueError('Semantic version required')
    if output.exists() or not source.is_dir():
        raise ValueError('Source must exist and output must be new')
    artifacts = sorted(p for p in source.rglob('*') if p.suffix in ('.apk', '.aab'))
    if not artifacts:
        raise ValueError('No Android outputs found')
    metadata = []
    seen = set()
    for path in artifacts:
        entry = inspect(path)
        kind = 'universal' if set(entry['abis']) == {'armeabi-v7a', 'arm64-v8a', 'x86_64'} else '-'.join(entry['abis'])
        name = f'yasomi-mobile-{version}-android-{kind}-signing-unverified.{entry["format"]}'
        if name in seen:
            raise ValueError('Duplicate Android variants: select one exact CI build per variant')
        seen.add(name)
        metadata.append((path, dict(entry, file=name)))
    output.mkdir(parents=True)
    for path, entry in metadata:
        shutil.copyfile(path, output / entry['file'])
    manifest = {'schema': 1, 'client': 'mobile-flutter', 'version': version,
                'engine_protocol': 1, 'platform': 'android', 'assets': [entry for _, entry in metadata]}
    (output / 'release-manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    (output / 'SHA256SUMS').write_text(''.join(f'{entry["sha256"]}  {entry["file"]}\n' for _, entry in metadata), encoding='utf-8')
    sbom = {'spdxVersion': 'SPDX-2.3', 'dataLicense': 'CC0-1.0', 'SPDXID': 'SPDXRef-DOCUMENT',
            'name': f'Yasomi Android artifact inventory {version}',
            'documentNamespace': f'https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/sbom/{uuid.uuid4()}',
            'creationInfo': {'creators': ['Tool: yasomi-android-artifacts-0.1.0'],
                             'created': datetime.datetime.now(datetime.UTC).strftime('%Y-%m-%dT%H:%M:%SZ')},
            'files': [{'fileName': entry['file'], 'SPDXID': f'SPDXRef-File-{index}',
                       'checksums': [{'algorithm': 'SHA256', 'checksumValue': entry['sha256']}],
                       'licenseConcluded': 'NOASSERTION', 'copyrightText': 'NOASSERTION'}
                      for index, (_, entry) in enumerate(metadata)],
            'relationships': [{'spdxElementId': 'SPDXRef-DOCUMENT', 'relationshipType': 'DESCRIBES',
                               'relatedSpdxElement': f'SPDXRef-File-{index}'} for index in range(len(metadata))]}
    (output / 'artifacts.spdx.json').write_text(json.dumps(sbom, indent=2), encoding='utf-8')
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=pathlib.Path)
    parser.add_argument('output', type=pathlib.Path)
    parser.add_argument('--version', required=True)
    args = parser.parse_args()
    package(args.source, args.output, args.version)
