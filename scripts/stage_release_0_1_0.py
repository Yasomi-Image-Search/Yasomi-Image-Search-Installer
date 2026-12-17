"""Stage the qualified 0.1.0 packages from immutable hosted Actions artifacts."""

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tempfile
from zipfile import ZipFile


VERSION = '0.1.0'
REPO = 'Yasomi-Image-Search/Yasomi-Image-Search-Installer'
# Label, successful central package run, exact artifact ID, selected formats, source evidence.
INPUTS = (
    ('rust-windows', 50030591867, 17105838086, {'.zip': 1}, True),
    ('flutter-windows', 50034739017, 17106299784, {'.zip': 1}, True),
    ('rust-linux', 50030597260, 17103668043, {'.deb': 1}, True),
    ('flutter-linux', 50034744334, 17106511400, {'.deb': 1}, True),
    ('rust-linux-rpm', 50030597260, 17103894554, {'.rpm': 1}, False),
    ('flutter-linux-rpm', 50034744334, 17107030870, {'.rpm': 1}, False),
    ('rust-linux-arch', 50030597260, 17104742532, {'.pkg.tar.zst': 1}, False),
    ('flutter-linux-arch', 50034744334, 17107381655, {'.pkg.tar.zst': 1}, False),
    ('rust-linux-appimage', 50030597260, 17104901928, {'.AppImage': 1}, False),
    ('flutter-linux-appimage', 50034744334, 17107265841, {'.AppImage': 1}, False),
    ('rust-linux-flatpak', 50030597260, 17105096756, {'.flatpak': 1}, False),
    ('flutter-linux-flatpak', 50034744334, 17106202314, {'.flatpak': 1}, False),
    ('mobile-android', 50031997697, 17105780558, {'.apk': 4, '.aab': 1}, True),
)
EVIDENCE_FILES = ('actions-assets.json', 'candidate-files.spdx.json', 'source-provenance.json',
                  'package-info.json', 'release-manifest.json', 'signing-evidence.json', 'client-audit.json')


def api(endpoint):
    return json.loads(subprocess.check_output(['gh', 'api', f'repos/{REPO}/{endpoint}']))


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def copy_member(archive, member, output):
    with archive.open(member) as original, output.open('xb') as copy:
        shutil.copyfileobj(original, copy)


def stage(assets, evidence, temporary):
    run_records = {}
    manifest = []
    for label, run_id, artifact_id, formats, has_sources in INPUTS:
        if run_id not in run_records:
            run = api(f'actions/runs/{run_id}')
            if run['conclusion'] != 'success' or run['path'] != '.github/workflows/package.yml':
                raise ValueError(f'Package run {run_id} lacks successful central qualification')
            run_records[run_id] = run
        artifact = api(f'actions/artifacts/{artifact_id}')
        if artifact['workflow_run']['id'] != run_id or artifact['expired']:
            raise ValueError(f'Artifact {artifact_id} does not match package run {run_id}')
        archive_path = temporary / f'{artifact_id}.zip'
        print(f'{label}: validating exact Actions artifact {artifact_id}', flush=True)
        with archive_path.open('xb') as stream:
            subprocess.run(['gh', 'api', f'repos/{REPO}/actions/artifacts/{artifact_id}/zip'],
                           stdout=stream, check=True)
        digest = f'sha256:{sha(archive_path)}'
        if artifact['digest'] != digest:
            raise ValueError(f'Artifact archive digest mismatch for {label}')
        with ZipFile(archive_path) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f'Duplicate archive entries for {label}')
            inventory = json.loads(archive.read('actions-assets.json'))['assets']
            android_signatures = {}
            if label == 'mobile-android':
                android_signatures = {item['file']: item['signature_state'] for item in
                                      json.loads(archive.read('signing-evidence.json'))['assets']}
            for extension, count in formats.items():
                candidates = [item for item in inventory if item['kind'] == 'package'
                              and not item['test_only'] and item['file'].endswith(extension)
                              and VERSION in PurePosixPath(item['file']).name]
                if extension in {'.zip', '.deb', '.apk', '.aab'}:
                    candidates = [item for item in candidates if '/' not in item['file']]
                if len(candidates) != count:
                    raise ValueError(f'{label} expected {count} {extension} assets, found {candidates}')
                for item in candidates:
                    if label == 'mobile-android' and android_signatures.get(item['file']) != 'unsigned':
                        raise ValueError(f"Android package has unexpected signing evidence: {item['file']}")
                    name = PurePosixPath(item['file']).name.replace('-signing-unverified.', '-unsigned.')
                    if not re.fullmatch(r'yasomi-[A-Za-z0-9._-]+', name):
                        raise ValueError(f'Unexpected package filename {name}')
                    target = assets / name
                    copy_member(archive, item['file'], target)
                    if target.stat().st_size != item['bytes'] or sha(target) != item['sha256']:
                        raise ValueError(f'Package digest or size mismatch for {name}')
                    manifest.append({'file': name, 'bytes': item['bytes'], 'sha256': item['sha256'],
                                     'signing': 'unsigned', 'variant': label, 'format': extension[1:],
                                     'source_artifact': artifact_id, 'source_artifact_digest': digest,
                                     'qualification_run': run_id})
            section = evidence / label
            section.mkdir()
            for name in EVIDENCE_FILES:
                if name in names:
                    copy_member(archive, name, section / name)
            if has_sources:
                for source in ('corresponding-client-source.zip', 'corresponding-installer-source.zip'):
                    copy_member(archive, source, section / source)
            for item in inventory:
                if item['kind'] == 'compliance' and not item['test_only']:
                    copy_member(archive, item['file'], section / PurePosixPath(item['file']).name)
        archive_path.unlink()
    return manifest


def main():
    if os.environ.get('GITHUB_ACTIONS') != 'true' or os.environ.get('GITHUB_REPOSITORY') != REPO:
        raise SystemExit('Run staging in the central Installer GitHub Actions workflow')
    assets = Path('release-assets')
    assets.mkdir()
    with tempfile.TemporaryDirectory() as work:
        temporary = Path(work)
        evidence = temporary / 'sources-and-evidence'
        evidence.mkdir()
        packages = stage(assets, evidence, temporary)
        support = Path(shutil.make_archive(str(assets / f'yasomi-{VERSION}-sources-and-evidence'),
                                          'zip', evidence))
    files = sorted(assets.iterdir())
    (assets / 'release-manifest.json').write_text(json.dumps({
        'version': VERSION, 'prerelease': True, 'installer_commit': os.environ['RELEASE_TARGET'],
        'packages': sorted(packages, key=lambda item: item['file']),
        'sources_and_evidence': {'file': support.name, 'bytes': support.stat().st_size, 'sha256': sha(support)},
    }, indent=2) + '\n', encoding='utf-8')
    (assets / 'SHA256SUMS').write_text(''.join(f'{sha(path)}  {path.name}\n' for path in
                                             sorted([*files, assets / 'release-manifest.json'])), encoding='utf-8')


if __name__ == '__main__':
    main()
