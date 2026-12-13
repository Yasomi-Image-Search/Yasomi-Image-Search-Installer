"""Archive verified installer tools and their original compliance evidence."""
import argparse
import hashlib
import json
import pathlib
import re
import zipfile
from bundle import reject_secrets
from windows_msix import validate_executable

TOOLS = ('yasomi-setup.exe', 'yasomi-install.exe', 'yasomi-package.exe', 'yasomi-update.exe')


def build(payload, output, version):
    if not payload.is_dir() or payload.is_symlink() or payload.is_junction() or not re.fullmatch(r'\d+\.\d+\.\d+', version) or output.exists() or output.resolve().is_relative_to(payload.resolve()):
        raise ValueError('Require a numeric version and new separate output')
    for name in TOOLS:
        validate_executable(payload / name, 'x86_64')
    for name in ('LICENSE', 'FONT-OFL.txt', 'source-provenance.json', 'signing-evidence.json', 'dependency-sbom.json', 'dependency-notices/selected-release-notices.json'):
        if not (payload / name).is_file():
            raise ValueError('Bootstrap lacks required source/license/compliance evidence')
    selected = json.loads((payload / 'dependency-notices/selected-release-notices.json').read_text(encoding='utf-8'))
    if not selected['selected_package_count'] or selected['missing_inventory_records'] or selected['unresolved_selected']:
        raise ValueError('Selected bootstrap dependency notices are incomplete')
    signatures = json.loads((payload / 'signing-evidence.json').read_text(encoding='utf-8'))
    if len(signatures) != len(TOOLS) or {entry['file'] for entry in signatures} != set(TOOLS) or any(entry['status'] != 'NotSigned' for entry in signatures):
        raise ValueError('Development bootstrap requires explicit unsigned PE evidence')
    entries = []
    for path in sorted(payload.rglob('*')):
        if path.is_symlink() or path.is_junction() or not path.resolve().is_relative_to(payload.resolve()):
            raise ValueError('Bootstrap input may not contain links')
        relative = path.relative_to(payload)
        reject_secrets(relative)
        if not path.is_file():
            continue
        if path.suffix.lower() == '.exe' and relative.as_posix() not in TOOLS:
            raise ValueError('Unexpected executable in bootstrap evidence')
        if path.stat().st_size > 2 * 1024**3:
            raise ValueError('Bootstrap file exceeds the bound')
        with path.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        entries.append({'file': relative.as_posix(), 'sha256': digest, 'bytes': path.stat().st_size})
    hashes = {entry['file']: entry['sha256'] for entry in entries}
    if any(entry['sha256'] != hashes[entry['file']] for entry in signatures):
        raise ValueError('PE signing evidence differs from actual tool bytes')
    manifest = {'schema': 1, 'edition': 'installer', 'version': version, 'platform': 'windows', 'architecture': 'x86_64',
                'production_release': False, 'package_signing': 'unsigned', 'files': entries,
                'source': json.loads((payload / 'source-provenance.json').read_text(encoding='utf-8')),
                'runtime_requirements': 'Windows10/11 x64 with supported UCRT and Microsoft Visual C++ runtime; OS/runtime components are not bundled',
                'client_payload_included': False}
    output.mkdir(parents=True)
    (output / 'bootstrap-manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    archive = output / f'yasomi-installer-{version}-windows-x86_64-unsigned.zip'
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as package:
        for entry in entries:
            package.write(payload / entry['file'], entry['file'])
        package.writestr('bootstrap-manifest.json', json.dumps(manifest, indent=2))
    with archive.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    (output / 'SHA256SUMS').write_text(f'{digest}  {archive.name}\n', encoding='utf-8')
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('payload', type=pathlib.Path)
    parser.add_argument('output', type=pathlib.Path)
    parser.add_argument('version')
    arguments = parser.parse_args()
    build(arguments.payload, arguments.output, arguments.version)
