"""Inspect producer-retained Android runtime inputs; never claim coverage from SPDX alone."""
import hashlib
import json
import os
import pathlib
import re
import sys
from runtime_notices import MAX_TEXT, archive_notices, pom_licenses, retained_file, text_bytes


def review(root, output, expected_commit):
    with (root / 'runtime.json').open('rb') as stream:
        raw = stream.read(8 * 1024**2 + 1)
    if len(raw) > 8 * 1024**2:
        raise ValueError('Runtime inventory exceeds the bound')
    data = json.loads(raw)
    if not re.fullmatch(r'[0-9a-f]{40}', expected_commit) or data.get('source_commit') != expected_commit or data.get('schema') != 1 or data.get('configuration') != 'releaseRuntimeClasspath':
        raise ValueError('Require the exact source-bound release runtime inventory')
    components = data['components']
    if not components or len(components) > 2000 or len({component['id'] for component in components}) != len(components):
        raise ValueError('Invalid or ambiguous runtime component identities')
    output.mkdir(parents=True, exist_ok=False)
    (output / 'runtime.json').write_bytes(raw)
    (output / 'texts').mkdir()
    (output / 'metadata').mkdir()
    checked = {}
    bodies = {}
    rows = []

    def verified(reference):
        key = (reference['path'], reference['sha256'], reference['bytes'])
        if key not in checked:
            checked[key] = retained_file(root, reference)
        return checked[key]

    def retain_text(body, provenance):
        digest = hashlib.sha256(body).hexdigest()
        if digest not in bodies:
            if sum(bodies.values()) + len(body) > 256 * 1024**2:
                raise ValueError('Total retained runtime notice text exceeds the bound')
            bodies[digest] = len(body)
            (output / 'texts' / (digest + '.txt')).write_bytes(body)
        return dict(provenance, text_sha256=digest, text_path='texts/' + digest + '.txt')

    def direct_notice(reference, provenance):
        path = verified(reference)
        with path.open('rb') as stream:
            body = stream.read(MAX_TEXT + 1)
        return retain_text(text_bytes(body), dict(provenance, retained_input=reference))

    for component in components:
        row = dict(component, extracted_notices=[], declared_pom_licenses=[])
        for role in ('artifacts', 'published_artifacts', 'source_artifacts'):
            for entry in component.get(role, []):
                reference = entry.get('file', entry)
                path = verified(reference)
                if path.suffix.lower() in ('.jar', '.aar', '.zip'):
                    for member, body in archive_notices(path):
                        row['extracted_notices'].append(retain_text(body, {'role': role, 'retained_input': reference, 'archive_entry': member}))
        for reference in component.get('pom_artifacts', []):
            path = verified(reference)
            declarations = pom_licenses(path)
            destination = output / 'metadata' / (reference['sha256'] + '.pom')
            # pom_licenses already enforced the bounded original input size.
            destination.write_bytes(path.read_bytes())
            row['declared_pom_licenses'].append({'retained_input': reference, 'licenses': declarations, 'pom_path': 'metadata/' + destination.name})
        plugin = component.get('pub_plugin')
        if plugin:
            if plugin.get('pubspec'):
                path = verified(plugin['pubspec'])
                if path.stat().st_size > 1024**2:
                    raise ValueError('Plugin pubspec exceeds the bound')
                (output / 'metadata' / (plugin['pubspec']['sha256'] + '.pubspec.yaml')).write_bytes(path.read_bytes())
            for entry in plugin.get('notices', []):
                row['extracted_notices'].append(direct_notice(entry['file'], {'role': 'pub_plugin', 'source_relative_path': entry['source_relative_path']}))
        rows.append(row)
    sdk = data.get('flutter_sdk', {})
    sdk_notices = [direct_notice(entry['file'], {'role': 'flutter_sdk', 'sdk_relative_path': entry['sdk_relative_path']}) for entry in sdk.get('notices', [])]
    project_notices = [direct_notice(reference, {'role': 'project'}) for reference in data.get('project_notices', [])]
    lock = verified(data['pubspec_lock'])
    if lock.stat().st_size > 8 * 1024**2:
        raise ValueError('Pub lock exceeds the bound')
    (output / 'metadata' / 'pubspec.lock').write_bytes(lock.read_bytes())
    result = {'schema': 1, 'source_commit': expected_commit, 'configuration': data['configuration'],
              'qualification': 'inspection only; full license-text coverage has not been approved',
              'production_release': False, 'full_text_coverage_verified': False,
              'components': rows, 'flutter_sdk': sdk, 'sdk_notices': sdk_notices,
              'project_notices': project_notices, 'os_provided': data.get('os_provided', []),
              'packages': data.get('packages', []), 'verified_distinct_input_count': len(checked)}
    (output / 'review.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    return result


if __name__ == '__main__':
    if os.environ.get('GITHUB_ACTIONS') != 'true':
        raise SystemExit('Hosted runtime inspection only')
    review(pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), sys.argv[3])
