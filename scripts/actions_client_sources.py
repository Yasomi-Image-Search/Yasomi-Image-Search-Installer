"""Prepare exact collected source for fresh hosted audit/SBOM/notice checks."""
import os
import pathlib
import re
import shutil
import stat
import sys
import tomllib
import zipfile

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
minimums = {'serde_json': (1, 0, 157), 'pin-project-lite': (0, 2, 19),
            'serde': (1, 0, 230), 'serde_core': (1, 0, 230), 'serde_derive': (1, 0, 230)}
packages = tomllib.loads(lock.read_text(encoding='utf-8'))['package']
if minimums.keys() - {package['name'] for package in packages}:
    raise ValueError('Client lock is missing a required reviewed dependency')
for package in packages:
    if package['name'] not in minimums:
        continue
    version = package['version']
    if not re.fullmatch(r'\d+\.\d+\.\d+', version) or tuple(map(int, version.split('.'))) < minimums[package['name']]:
        raise ValueError(f"Client lock needs the reviewed dependency minimum for {package['name']}")
shutil.copyfile(source / 'LICENSE', root / 'bundle/CLIENT-LICENSE')
font_license = source / 'assets/fonts/OFL.txt'
if font_license.is_file():
    shutil.copyfile(font_license, root / 'bundle/CLIENT-FONT-OFL.txt')
    provenance = font_license.with_name('README.md')
    if provenance.is_file():
        shutil.copyfile(provenance, root / 'bundle/CLIENT-FONT-PROVENANCE.md')
with pathlib.Path(os.environ['GITHUB_ENV']).open('a', encoding='utf-8') as environment:
    environment.write(f'CLIENT_MANIFEST={manifest}\nCLIENT_LOCK={lock}\nCLIENT_RUST_SOURCE={manifest.parent}\n')
