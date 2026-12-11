"""Require full notice coverage for the recorded normal/build release tree."""
import json
import pathlib
import re
import sys


def source_matches(record, origin):
    source = record.get('source')
    if not origin:
        return source == 'registry+https://github.com/rust-lang/crates.io-index'
    if source and source.startswith('git+'):
        resolved_url, resolved_hash = source[4:].rsplit('#', 1)
        if '#' not in origin:
            return False
        tree_url, tree_hash = origin.rsplit('#', 1)
        return (tree_url == resolved_url and re.fullmatch(r'[0-9a-f]{7,40}', tree_hash) is not None
                and len(resolved_hash) == 40 and resolved_hash.startswith(tree_hash))
    return source is None and bool(record.get('manifest_path')) and pathlib.Path(origin) == pathlib.Path(record['manifest_path']).parent


def review(inventory, tree):
    selected = {}
    missing = []
    for line in tree.splitlines():
        if not line.strip() or line.strip() == '[build-dependencies]':
            continue
        match = re.fullmatch(r'([A-Za-z0-9_-]+) v([^\s]+)(.*)', line)
        if not match:
            raise ValueError(f'Unexpected release-tree record: {line}')
        name, version, suffix = match.groups()
        for _ in range(2):
            suffix = re.sub(r'\s+\((?:\*|proc-macro)\)$', '', suffix)
        origin = suffix.strip()
        if origin:
            if not (origin.startswith('(') and origin.endswith(')')):
                raise ValueError(f'Unexpected package source: {line}')
            origin = origin[1:-1]
        matches = [record for record in inventory if record['name'] == name and record['version'] == version and source_matches(record, origin)]
        if len(matches) != 1 or not matches[0].get('package_id'):
            missing.append({'tree_record': line, 'matching_source_records': len(matches)})
            continue
        selected[matches[0]['package_id']] = matches[0]
    unresolved = [record for record in inventory if record.get('manual_review_required') is not False]
    return {'scope': 'selected normal/build release dependency graph; not runtime linkage',
            'features': 'Cargo default features, matching the recorded release build recipe',
            'selected_package_count': len(selected), 'missing_inventory_records': missing,
            'selected_identities': [{key: record.get(key) for key in ('package_id', 'name', 'version', 'source', 'manifest_path', 'packaged_vcs', 'notice_directory', 'notice_sha256')} for record in selected.values()],
            'unresolved_selected': [record for record in unresolved if record.get('package_id') in selected],
            'unresolved_nonselected': [record for record in unresolved if record.get('package_id') not in selected]}


if __name__ == '__main__':
    root = pathlib.Path(sys.argv[1])
    report = review(json.loads((root / 'inventory.json').read_text(encoding='utf-8')), (root / 'release-tree.txt').read_text(encoding='utf-8'))
    report['target'] = sys.argv[2]
    (root / 'selected-release-notices.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    if not report['selected_package_count'] or report['missing_inventory_records'] or report['unresolved_selected']:
        raise SystemExit('Selected normal/build release notice coverage is incomplete; see selected-release-notices.json')
