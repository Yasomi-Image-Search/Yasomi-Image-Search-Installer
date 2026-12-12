"""Collect dependency license/notice files from Cargo's resolved package sources.

Preserves packaged notices; missing notices require manual distribution review.
Does not invent license terms or replace corresponding-source obligations.
"""
import argparse
import hashlib
import json
import pathlib
import shutil
import subprocess
from collections import Counter

SUPPLEMENT_ROOT = pathlib.Path(__file__).resolve().parents[1] / 'assets/dependency-notices'


def collect(output: pathlib.Path, manifest_path=None, target=None, host=None):
    if output.exists():
        raise ValueError('License inventory destination must be new')
    command = ['cargo', 'metadata', '--locked', '--format-version', '1']
    if manifest_path:
        command.extend(['--manifest-path', str(pathlib.Path(manifest_path).resolve())])
    if target:
        command.extend(['--filter-platform', target])
    metadata = json.loads(subprocess.check_output(command, text=True, encoding='utf-8'))
    resolved = {node['id'] for node in metadata.get('resolve', {}).get('nodes', [])} if target else None
    packages_by_id = {package['id']: package for package in metadata['packages']}
    if target:
        if host is None:
            details = subprocess.check_output(['rustc', '-vV'], text=True, encoding='utf-8')
            host = next((line[6:].strip() for line in details.splitlines() if line.startswith('host: ')), None)
        if not host:
            raise ValueError('Missing actual Rust build-host identity')
        if host != target:
            host_command = command.copy()
            host_command[-1] = host
            host_metadata = json.loads(subprocess.check_output(host_command, text=True, encoding='utf-8'))
            packages_by_id.update({package['id']: package for package in host_metadata['packages']})
            resolved.update(node['id'] for node in host_metadata.get('resolve', {}).get('nodes', []))
    output.mkdir(parents=True)
    supplement_manifest = SUPPLEMENT_ROOT / 'manifest.json'
    supplements = json.loads(supplement_manifest.read_text(encoding='utf-8-sig'))['packages'] if supplement_manifest.exists() else []
    inventory = []
    packages = [package for package in packages_by_id.values() if resolved is None or package['id'] in resolved]
    counts = Counter((package['name'], package['version']) for package in packages)
    for package in packages:
        source = pathlib.Path(package['manifest_path']).parent
        files = set()
        if package.get('license_file'):
            path = source / package['license_file']
            if path.is_file() and not path.is_symlink():
                files.add(path)
        for path in source.iterdir():
            name = path.name.upper()
            if path.is_file() and not path.is_symlink() and name.startswith(('LICENSE', 'COPYING', 'NOTICE', 'COPYRIGHT')):
                files.add(path)
            elif path.is_dir() and not path.is_symlink() and name == 'LICENSES':
                files.update(p for p in path.rglob('*') if p.is_file() and not p.is_symlink())
        primary_files = set(files)
        # Embedded SDKs can have independent notices in addition to the crate's license.
        files.update(p for p in source.rglob('*') if p.is_file() and not p.is_symlink() and p.name.upper().startswith(('LICENSE', 'LICENCE', 'COPYING', 'NOTICE', 'COPYRIGHT')))
        directory = f'{package["name"]}-{package["version"]}'
        if counts[(package['name'], package['version'])] > 1:
            directory += '-' + hashlib.sha256(package['id'].encode('utf-8')).hexdigest()[:16]
        destination = output / directory
        copied = []
        primary_notice = False
        for path in sorted(files):
            if not path.resolve().is_relative_to(source.resolve()):
                continue
            relative = path.relative_to(source)
            notice_target = destination / relative
            notice_target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, notice_target)
            copied.append(relative.as_posix())
            primary_notice |= path in primary_files
        record = {'name': package['name'], 'version': package['version'],
                          'package_id': package['id'], 'manifest_path': package['manifest_path'],
                          'license': package.get('license'), 'source': package.get('source'),
                          'repository': package.get('repository'),
                          'notices': copied}
        vcs = source / '.cargo_vcs_info.json'
        if vcs.is_file() and not vcs.is_symlink():
            try:
                information = json.loads(vcs.read_text(encoding='utf-8'))
                if not isinstance(information, dict) or not isinstance(information.get('git'), dict):
                    raise ValueError('Invalid packaged VCS object')
                record['packaged_vcs'] = information
            except (ValueError, UnicodeError):
                record['provenance_error'] = 'Invalid packaged VCS metadata'
        for supplement in supplements:
            if package.get('source') != 'registry+https://github.com/rust-lang/crates.io-index':
                continue
            if any(package.get(key) != supplement[key] for key in ('name', 'version', 'repository')):
                continue
            if record.get('packaged_vcs', {}).get('git', {}).get('sha1') != supplement['vcs_revision']:
                continue
            for notice in supplement['notices']:
                path = SUPPLEMENT_ROOT / notice['file']
                if path.is_symlink() or not path.resolve().is_relative_to(SUPPLEMENT_ROOT.resolve()):
                    raise ValueError('Reviewed notice must stay inside the supplement directory')
                if hashlib.sha256(path.read_bytes()).hexdigest() != notice['sha256']:
                    raise ValueError('Reviewed upstream notice checksum mismatch')
                relative = pathlib.Path('reviewed-upstream') / path.name
                notice_target = destination / relative
                notice_target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, notice_target)
                copied.append(relative.as_posix())
                record.setdefault('supplemental_notice_sources', []).append(dict(notice, vcs_revision=supplement['vcs_revision']))
                primary_notice = True
        record['manual_review_required'] = not primary_notice
        record['notice_directory'] = directory
        record['notice_sha256'] = {name: hashlib.sha256((destination / name).read_bytes()).hexdigest() for name in copied}
        inventory.append(record)
    (output / 'inventory.json').write_text(json.dumps(inventory, indent=2), encoding='utf-8')
    scope = 'Union of target and actual-host resolved graphs' if target else 'Unfiltered all-platform resolved graph'
    (output / 'graph-scope.json').write_text(json.dumps({'requested_target': target, 'actual_build_host': host,
        'scope': scope + '; selected normal/build release tree is checked separately; no runtime linkage assertion'}, indent=2), encoding='utf-8')
    (output / 'README.txt').write_text(
        "Scope: Cargo's target and actual-host resolved build/test/runtime graphs; this is not an assertion that every package is linked into the shipped runtime. See graph-scope.json.\n"
        "Original crate and embedded SDK notices are preserved. Reviewed upstream supplements require an exact registry name/version/repository/VCS match and file checksum.\n"
        "Missing crate-level records remain explicitly marked in inventory.json. Normal/build release dependency trees accompany hosted review evidence.\n",
        encoding='utf-8')
    print(f'Collected notices for {sum(bool(p["notices"]) for p in inventory)}/{len(inventory)} packages; {sum(p["manual_review_required"] for p in inventory)} crate-level records require review; see inventory.json before distribution')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=pathlib.Path)
    parser.add_argument('--manifest-path', type=pathlib.Path)
    parser.add_argument('--target', help='Cargo target triple for a target-specific notice inventory')
    args = parser.parse_args()
    collect(args.output, args.manifest_path, args.target)
