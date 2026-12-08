"""Collect dependency license/notice files from Cargo's resolved package sources.

Preserves packaged notices; missing notices require manual distribution review.
Does not invent license terms or replace corresponding-source obligations.
"""
import argparse
import json
import pathlib
import shutil
import subprocess


def collect(output: pathlib.Path, manifest_path=None, target=None):
    if output.exists():
        raise ValueError('License inventory destination must be new')
    command = ['cargo', 'metadata', '--locked', '--format-version', '1']
    if manifest_path:
        command.extend(['--manifest-path', str(pathlib.Path(manifest_path).resolve())])
    if target:
        command.extend(['--filter-platform', target])
    metadata = json.loads(subprocess.check_output(command, text=True, encoding='utf-8'))
    resolved = {node['id'] for node in metadata.get('resolve', {}).get('nodes', [])} if target else None
    output.mkdir(parents=True)
    inventory = []
    for package in metadata['packages']:
        if resolved is not None and package['id'] not in resolved:
            continue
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
        destination = output / f'{package["name"]}-{package["version"]}'
        copied = []
        for path in sorted(files):
            if not path.resolve().is_relative_to(source.resolve()):
                continue
            relative = path.relative_to(source)
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            copied.append(relative.as_posix())
        inventory.append({'name': package['name'], 'version': package['version'],
                          'license': package.get('license'), 'source': package.get('source'),
                          'repository': package.get('repository'),
                          'notices': copied, 'manual_review_required': not copied})
        vcs = source / '.cargo_vcs_info.json'
        if vcs.is_file() and not vcs.is_symlink():
            try:
                information = json.loads(vcs.read_text(encoding='utf-8'))
                inventory[-1]['packaged_vcs'] = information
            except (ValueError, UnicodeError):
                inventory[-1]['provenance_error'] = 'Invalid packaged VCS metadata'
    (output / 'inventory.json').write_text(json.dumps(inventory, indent=2), encoding='utf-8')
    print(f'Collected notices for {sum(bool(p["notices"]) for p in inventory)}/{len(inventory)} packages; review inventory.json before distribution')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=pathlib.Path)
    parser.add_argument('--manifest-path', type=pathlib.Path)
    parser.add_argument('--target', help='Cargo target triple for a target-specific notice inventory')
    args = parser.parse_args()
    collect(args.output, args.manifest_path, args.target)
