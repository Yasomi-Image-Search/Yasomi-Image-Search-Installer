"""Assemble the combined Windows candidate from qualified per-edition packages."""

import argparse
import hashlib
import json
import pathlib
import re
import shutil
import stat
import subprocess
import zipfile

from bundle import bundle, reject_secrets
from collect import REPOS, validate_run

INSTALLER = 'Yasomi-Image-Search/Yasomi-Image-Search-Installer'
EXECUTABLE = {'rust': 'yasomi-desktop.exe', 'flutter': 'yasomi_desktop.exe'}


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def verify_asset(root, assets, filename):
    path = root / filename
    records = [row for row in assets['assets'] if row['file'] == filename]
    if path.is_symlink() or path.is_junction() or not path.is_file():
        raise ValueError(f'Qualified archive missing or not a regular file: {filename}')
    if len(records) != 1 or records[0]['bytes'] != path.stat().st_size:
        raise ValueError(f'Qualified archive size differs from its inventory: {filename}')
    sha = digest(path)
    if records[0]['sha256'] != sha:
        raise ValueError(f'Qualified archive SHA-256 differs from its inventory: {filename}')
    return sha


def expected_payload(root, edition, version):
    manifest = read_json(root / 'manifest.json')
    if (manifest.get('schema'), manifest.get('version'), manifest.get('platform'),
        manifest.get('architecture')) != (1, version, 'windows', 'x86_64'):
        raise ValueError(f'Unexpected package manifest for {edition}')
    expected = {}
    folded = set()
    for row in manifest['files']:
        path = row['path']
        size = row['bytes']
        sha = row['sha256']
        parts = path.split('/')
        if row['edition'] != edition or path.casefold() in folded:
            raise ValueError(f'Unexpected or duplicate entry for {edition}')
        if len(path) > 1024 or len(parts) < 2 or parts[0] != edition or any(
            not part or part in ('.', '..') or part.endswith((' ', '.'))
            or re.search(r'[\x00-\x1f<>:"\\|?*]', part)
            or pathlib.PureWindowsPath(part).is_reserved()
            for part in parts
        ):
            raise ValueError(f'Unsafe Windows manifest path for {edition}: {path[:200]!r}')
        reject_secrets(pathlib.PurePosixPath(path))
        if type(size) is not int or not 0 <= size <= 2 * 1024**3 or not re.fullmatch(r'[0-9a-f]{64}', sha):
            raise ValueError(f'Invalid manifest file size or SHA-256 for {edition}: {path[:200]!r}')
        expected[path] = (size, sha)
        folded.add(path.casefold())
    required = {f'{edition}/{EXECUTABLE[edition]}', f'{edition}/yasomi-setup.exe'}
    if (not required.issubset(expected) or len(expected) > 10_000
            or sum(size for size, _ in expected.values()) > 4 * 1024**3):
        raise ValueError(f'Missing executable or excessive manifest inventory for {edition}')
    return expected


def inventory(root):
    actual = {}
    for path in root.rglob('*'):
        if path.is_symlink() or path.is_junction():
            raise ValueError('Candidate payload must not contain links')
        relative = path.relative_to(root)
        reject_secrets(relative)
        if path.is_file():
            actual[relative.as_posix()] = (path.stat().st_size, digest(path))
    return actual


def difference(actual, expected):
    missing = sorted(expected.keys() - actual.keys())
    extra = sorted(actual.keys() - expected.keys())
    changed = sorted(name for name in actual.keys() & expected.keys() if actual[name] != expected[name])
    return (
        f'missing={len(missing)} {missing[:5]!r}, extra={len(extra)} {extra[:5]!r}, '
        f'changed={len(changed)} {[(name, expected[name], actual[name]) for name in changed[:5]]!r}'
    )


def extract_payload(archive, output, edition, expected):
    with zipfile.ZipFile(archive) as source:
        members = source.infolist()
        names = {member.filename for member in members}
        if len(names) != len(members) or names != expected.keys():
            raise ValueError(f'ZIP paths differ from the qualified {edition} manifest')
        for member in members:
            mode = (member.external_attr >> 16) & 0xFFFF
            if (member.is_dir() or stat.S_IFMT(mode) not in (0, stat.S_IFREG)
                    or member.external_attr & 0x400 or member.flag_bits & 1
                    or member.file_size != expected[member.filename][0]):
                raise ValueError(f'Unsafe ZIP member or declared size: {member.filename[:200]!r}')
        output.mkdir()
        actual = {}
        for member in members:
            destination = output.joinpath(*member.filename.split('/'))
            destination.parent.mkdir(parents=True, exist_ok=True)
            size = 0
            sha = hashlib.sha256()
            with source.open(member) as reader, destination.open('xb') as writer:
                while block := reader.read(1024 * 1024):
                    size += len(block)
                    if size > member.file_size:
                        raise ValueError(f'Extracted byte limit exceeded: {member.filename[:200]!r}')
                    sha.update(block)
                    writer.write(block)
            actual[member.filename] = (size, sha.hexdigest())
    if actual != expected:
        raise ValueError(f'Payload bytes differ from the qualified {edition} manifest: {difference(actual, expected)}')
    return actual


def collect_candidate(root, edition, run_id, client_sha, installer_sha, engine_sha, version):
    metadata = json.loads(subprocess.check_output(
        ['gh', 'api', f'repos/{INSTALLER}/actions/runs/{run_id}'], encoding='utf-8'))
    validate_run(metadata, installer_sha)
    if (metadata.get('path'), metadata.get('event'),
        (metadata.get('head_repository') or {}).get('full_name')) != (
            '.github/workflows/package.yml', 'workflow_dispatch', INSTALLER):
        raise ValueError('Expected the trusted single-edition packaging workflow')
    name = f'package-candidate-{edition}-windows-x86_64'
    subprocess.run(
        ['gh', 'run', 'download', str(run_id), '--repo', INSTALLER, '--name', name,
         '--dir', str(root)], check=True)
    origin = read_json(root / 'source-provenance.json')
    if (origin.get('repository'), origin.get('commit'), origin.get('engine_commit'),
        origin.get('signed')) != ('Yasomi-Image-Search/' + REPOS[edition], client_sha,
                                  engine_sha, False):
        raise ValueError(f'Unexpected client provenance for {edition}')
    assets = read_json(root / 'actions-assets.json')
    if assets.get('production_release') is not False:
        raise ValueError('Expected development package inventory')
    filename = f'yasomi-{edition}-{version}-windows-x86_64-unsigned.zip'
    archive_sha = verify_asset(root, assets, filename)
    expected = expected_payload(root, edition, version)
    exploded = inventory(root / 'payload')
    if exploded != expected:
        print(f'{edition}: separately uploaded payload differs from the original manifest: {difference(exploded, expected)}')
    actual = extract_payload(root / filename, root / 'verified-payload', edition, expected)
    payload = root / 'verified-payload' / edition
    gui = read_json(payload / 'installer-source-provenance.json')
    if (gui.get('repository'), gui.get('commit'), gui.get('run_id'), gui.get('setup_sha256')) != (
        INSTALLER, installer_sha, str(run_id), actual[f'{edition}/yasomi-setup.exe'][1]
    ):
        raise ValueError(f'Unexpected installer provenance for {edition}')
    for file in ('native-dependency-notices/selected-release-notices.json',
                 'installer-dependency-notices/selected-release-notices.json',
                 'client-native-dependencies.json', 'installer-native-dependencies.json'):
        if not (payload / file).is_file():
            raise ValueError(f'Missing dependency evidence for {edition}: {file}')
    return payload, {
        'central_run_id': run_id, 'central_run_attempt': metadata['run_attempt'],
        'central_artifact': name, 'portable_archive_sha256': archive_sha, 'client': origin,
        'source_archive_sha256': {
            component: verify_asset(root, assets, f'corresponding-{component}-source.zip')
            for component in ('client', 'installer')
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for edition in EXECUTABLE:
        parser.add_argument(f'--{edition}-run', type=int, required=True)
        parser.add_argument(f'--{edition}-commit', required=True)
    parser.add_argument('--installer-commit', required=True)
    parser.add_argument('--engine-commit', required=True)
    parser.add_argument('--version', required=True)
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._+-]{0,100}', args.version):
        raise ValueError('Unsafe version identifier')
    input_dir = pathlib.Path('qualified-editions')
    input_dir.mkdir()
    staging = pathlib.Path('combined-payload')
    staging.mkdir()
    provenance = {}
    for edition in EXECUTABLE:
        run = getattr(args, f'{edition}_run')
        root = input_dir / edition
        payload, evidence = collect_candidate(
            root, edition, run, getattr(args, f'{edition}_commit'),
            args.installer_commit, args.engine_commit, args.version)
        shutil.copytree(payload, staging / edition)
        provenance[edition] = evidence

    candidate = pathlib.Path('combined-candidate')
    bundle(staging, candidate, args.version, 'windows', 'x86_64')
    setup = candidate / 'yasomi-setup.exe'
    shutil.copyfile(candidate / 'payload/rust/yasomi-setup.exe', setup)
    sources = candidate / 'sources'
    sources.mkdir()
    for edition in EXECUTABLE:
        root = input_dir / edition
        for component in ('client', 'installer'):
            name = f'corresponding-{component}-source.zip'
            target = sources / f'{edition}-{name}'
            shutil.copyfile(root / name, target)
    (candidate / 'source-provenance.json').write_text(json.dumps({
        'schema': 1, 'installer_commit': args.installer_commit,
        'engine_commit': args.engine_commit, 'editions': provenance,
        'setup_sha256': digest(setup), 'signed': False,
    }, indent=2), encoding='utf-8')
    (candidate / 'README.txt').write_text(
        'Windows x64 candidate with Rust and Flutter editions.\n'
        'The portable ZIP contains the edition directories.\n'
        'Offline setup requires a publisher-trusted setup build and a signed manifest.\n'
        'This candidate has no publisher trust or release signature configured.\n',
        encoding='utf-8')
    sums = candidate / 'SHA256SUMS'
    with sums.open('a', encoding='utf-8') as stream:
        for path in (setup, candidate / 'manifest.json', candidate / 'source-provenance.json',
                     *sorted(sources.iterdir())):
            stream.write(f'{digest(path)}  {path.relative_to(candidate).as_posix()}\n')


if __name__ == '__main__':
    main()
