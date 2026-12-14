"""Prepare exact collected source for fresh hosted audit/SBOM/notice checks."""
import os
import hashlib
import json
import pathlib
import re
import shutil
import stat
import sys
import tomllib
import zipfile
from dependency_policy import require_engine, validate

if os.environ.get('GITHUB_ACTIONS') != 'true':
    raise SystemExit('Source qualification runs only on GitHub Actions')
edition, directory = sys.argv[1:]
if edition not in ('rust', 'flutter', 'mobile'):
    raise ValueError('Unknown client edition')
root = pathlib.Path(directory).resolve()
destination = root / 'source-for-qualification'
destination.mkdir()
with zipfile.ZipFile(root / 'corresponding-client-source.zip') as archive:
    entries = archive.infolist()
    if len(entries) > 100_000 or sum(entry.file_size for entry in entries) > 1024**3:
        raise ValueError('Source archive exceeds qualification bounds')
    for entry in entries:
        path = pathlib.PurePosixPath(entry.filename)
        if path.is_absolute() or '..' in path.parts or '\\' in entry.filename or ':' in entry.filename or stat.S_ISLNK(entry.external_attr >> 16):
            raise ValueError('Unsafe source archive path or link')
        archive.extract(entry, destination)
roots = list(destination.iterdir())
if len(roots) != 1 or not roots[0].is_dir() or not re.fullmatch(r'[A-Za-z0-9_.-]+', roots[0].name):
    raise ValueError('Expected one GitHub source archive root')
source = roots[0]
manifest = source / ('Cargo.toml' if edition == 'rust' else 'rust/Cargo.toml')
lock = manifest.with_name('Cargo.lock')
if not manifest.is_file() or not lock.is_file() or not (source / 'LICENSE').is_file():
    raise ValueError('Exact client manifest, lock and license are required')
packages = tomllib.loads(lock.read_text(encoding='utf-8'))['package']
validate(packages)
engine_commit = require_engine(packages, os.environ.get('EXPECTED_ENGINE_COMMIT'))
origin_path = root / 'origin.json'
origin = json.loads(origin_path.read_text(encoding='utf-8'))
origin['engine_commit'] = engine_commit
origin['engine_lock_sha256'] = hashlib.sha256(lock.read_bytes()).hexdigest()
origin_path.write_text(json.dumps(origin, indent=2), encoding='utf-8')
shutil.copyfile(source / 'LICENSE', root / 'bundle/CLIENT-LICENSE')
font_license = source / 'assets/fonts/OFL.txt'
if font_license.is_file():
    shutil.copyfile(font_license, root / 'bundle/CLIENT-FONT-OFL.txt')
    provenance = font_license.with_name('README.md')
    if provenance.is_file():
        shutil.copyfile(provenance, root / 'bundle/CLIENT-FONT-PROVENANCE.md')
with pathlib.Path(os.environ['GITHUB_ENV']).open('a', encoding='utf-8') as environment:
    environment.write(f'CLIENT_MANIFEST={manifest}\nCLIENT_LOCK={lock}\nCLIENT_RUST_SOURCE={manifest.parent}\n')
