"""Assemble the combined Windows candidate from qualified per-edition packages."""

import argparse
import hashlib
import json
import pathlib
import shutil
import subprocess

from bundle import bundle, reject_secrets
from collect import REPOS, validate_run

INSTALLER = 'Yasomi-Image-Search/Yasomi-Image-Search-Installer'
EXECUTABLE = {'rust': 'yasomi-desktop.exe', 'flutter': 'yasomi_desktop.exe'}


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def verify_sources(root):
    assets = read_json(root / 'actions-assets.json')
    if assets.get('production_release') is not False:
        raise ValueError('Expected development package inventory')
    sources = {}
    for component in ('client', 'installer'):
        filename = f'corresponding-{component}-source.zip'
        path = root / filename
        sha = digest(path)
        records = [row for row in assets['assets'] if row['file'] == filename]
        if len(records) != 1 or (records[0]['bytes'], records[0]['sha256']) != (path.stat().st_size, sha):
            raise ValueError(f'Qualified source archive no longer matches its inventory: {filename}')
        sources[component] = sha
    return sources


def verify_payload(root, edition, version):
    manifest = read_json(root / 'manifest.json')
    if (manifest.get('schema'), manifest.get('version'), manifest.get('platform'),
        manifest.get('architecture')) != (1, version, 'windows', 'x86_64'):
        raise ValueError(f'Unexpected package manifest for {edition}')
    expected = {}
    for row in manifest['files']:
        if row['edition'] != edition or row['path'] in expected:
            raise ValueError(f'Unexpected or duplicate entry for {edition}')
        expected[row['path']] = (row['bytes'], row['sha256'])
    actual = {}
    for path in (root / 'payload').rglob('*'):
        if path.is_symlink() or path.is_junction():
            raise ValueError('Candidate payload must not contain links')
        relative = path.relative_to(root / 'payload')
        reject_secrets(relative)
        if path.is_file():
            actual[relative.as_posix()] = (path.stat().st_size, digest(path))
    required = {f'{edition}/{EXECUTABLE[edition]}', f'{edition}/yasomi-setup.exe'}
    if actual != expected or not required.issubset(actual):
        raise ValueError(f'Payload bytes differ from the qualified {edition} manifest')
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
    actual = verify_payload(root, edition, version)
    payload = root / 'payload' / edition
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
        'central_artifact': name, 'client': origin, 'source_archive_sha256': verify_sources(root),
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
