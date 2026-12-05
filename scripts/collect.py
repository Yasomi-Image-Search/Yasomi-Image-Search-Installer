"""Collect an exact successful client CI run; never run downloaded binaries."""
import argparse
import json
import pathlib
import re
import subprocess
import shutil
from bundle import reject_secrets

REPOS = {
    'rust': 'Yasomi-Image-Search-Desktop-Rust',
    'flutter': 'Yasomi-Image-Search-Desktop-Dart',
    'mobile': 'Yasomi-Image-Search-Mobile-Dart',
}

def normalize_native(payload: pathlib.Path):
    # upload-artifact preserves target/release when screenshots share the artifact root.
    for name in ('yasomi-desktop', 'yasomi-desktop.exe'):
        nested = payload / 'target' / 'release' / name
        flat = payload / name
        if nested.is_file():
            if nested.is_symlink() or flat.exists():
                raise ValueError('Ambiguous native artifact executable')
            shutil.copyfile(nested, flat)
            flat.chmod(0o755)
            nested.unlink()
            for directory in (nested.parent, nested.parent.parent):
                if not any(directory.iterdir()):
                    directory.rmdir()

def stage_bundle(edition: str, payload: pathlib.Path, output: pathlib.Path):
    source = payload
    if edition == 'flutter':
        executables = [p for p in payload.rglob('*') if p.name in ('yasomi_desktop', 'yasomi_desktop.exe') and p.is_file()]
        if len(executables) != 1:
            raise ValueError('Expected exactly one complete Flutter desktop bundle')
        source = executables[0].parent
    for path in [source, *source.rglob('*')]:
        if path.is_symlink() or path.is_junction():
            raise ValueError('Collected build output must not contain links')
        reject_secrets(path.relative_to(source))
    shutil.copytree(source, output, symlinks=True)

def validate_run(metadata: dict, expected_sha: str):
    if not re.fullmatch(r'[0-9a-f]{40}', expected_sha):
        raise ValueError('Expected commit must be a complete lowercase Git SHA')
    if metadata.get('status') != 'completed' or metadata.get('conclusion') != 'success':
        raise ValueError('Only completed successful CI runs may be packaged')
    if metadata.get('head_sha') != expected_sha:
        raise ValueError('CI run does not match expected source revision')
    if metadata.get('event') not in ('push', 'workflow_dispatch'):
        raise ValueError('Only trusted push or manually dispatched CI runs may be collected')

def collect(edition: str, run_id: int, expected_sha: str, artifact: str, output: pathlib.Path):
    if edition not in REPOS or run_id < 1:
        raise ValueError('Invalid client or run ID')
    if output.exists():
        raise ValueError('Output directory must not already exist')
    repo = 'Yasomi-Image-Search/' + REPOS[edition]
    metadata = json.loads(subprocess.check_output(
        ['gh', 'api', f'repos/{repo}/actions/runs/{run_id}'], text=True, encoding='utf-8'))
    validate_run(metadata, expected_sha)
    output.mkdir(parents=True)
    subprocess.run(['gh', 'run', 'download', str(run_id), '--repo', repo,
                    '--name', artifact, '--dir', str(output / 'payload' / edition)], check=True)
    if edition == 'rust':
        normalize_native(output / 'payload' / edition)
    stage_bundle(edition, output / 'payload' / edition, output / 'bundle')
    with (output / 'corresponding-client-source.zip').open('xb') as archive:
        subprocess.run(['gh', 'api', f'repos/{repo}/zipball/{expected_sha}'], stdout=archive, check=True)
    (output / 'origin.json').write_text(json.dumps({
        'repository': repo, 'run_id': run_id, 'commit': expected_sha,
        'artifact': artifact, 'workflow': metadata.get('path'),
        'signed': False,
    }, indent=2), encoding='utf-8')

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('edition', choices=REPOS)
    parser.add_argument('run_id', type=int)
    parser.add_argument('commit')
    parser.add_argument('artifact')
    parser.add_argument('output', type=pathlib.Path)
    args = parser.parse_args()
    collect(args.edition, args.run_id, args.commit, args.artifact, args.output)
