"""Bind every selected Android runtime row to original full texts and exact packages."""
import argparse
import datetime
import hashlib
import json
import os
import pathlib
import re
import shutil
import uuid
from urllib.parse import quote
from runtime_notices import MAX_TEXT, pom_licenses, pom_parent, text_bytes
from runtime_supplements import APACHE_DECLARATIONS, APACHE_URL

APACHE_SHA256 = 'cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30'


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def bounded(path, limit=MAX_TEXT):
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError('Coverage metadata/text exceeds the bound')
    return data


def scalar(text, key, indentation=0):
    matches = re.findall(r'^' + ' ' * indentation + re.escape(key) + r':[ \t]*([\"\x27]?)([A-Za-z0-9_./:+-]+)\1[ \t]*(?:#.*)?\r?$', text, re.M)
    if len(matches) != 1:
        raise ValueError(f'Unsupported or ambiguous locked scalar: {key}')
    return matches[0][1]


def locked_plugin(lock, name):
    match = re.search(r'^  ' + re.escape(name) + r':\s*\n((?: {4,}[^\n]*\n?)+)', lock, re.M)
    if not match:
        raise ValueError('Selected plugin missing from exact pub lock')
    block = match[1]
    result = {'name': name, 'version': scalar(block, 'version', 4), 'source': scalar(block, 'source', 4)}
    if result['source'] == 'hosted':
        result['archive_sha256'] = scalar(block, 'sha256', 6)
        result['registry_url'] = scalar(block, 'url', 6)
        if not re.fullmatch(r'[0-9a-f]{64}', result['archive_sha256']):
            raise ValueError('Hosted plugin lacks exact archive checksum')
    elif result['source'] == 'path':
        result['path'] = scalar(block, 'path', 6)
    else:
        raise ValueError('Selected plugin source needs an explicit provenance review')
    return result


def cover(root, output, expected_commit, source_root, package_root):
    if output.resolve().is_relative_to(root.resolve()):
        raise ValueError('Coverage output must be separate from immutable input')
    report = json.loads(bounded(root / 'review.json'))
    runtime = json.loads(bounded(root / 'runtime.json'))
    supplements = json.loads(bounded(root / 'supplements/provenance.json'))
    if not re.fullmatch(r'[0-9a-f]{40}', expected_commit) or any(data['source_commit'] != expected_commit for data in (report, runtime, supplements)):
        raise ValueError('Runtime coverage source identities differ')
    raw_rows = {row['id']: row for row in runtime['components']}
    if report.get('schema') != 1 or runtime.get('schema') != 1 or report['configuration'] != 'releaseRuntimeClasspath' or len(raw_rows) != len(runtime['components']) or len(report['components']) != len(raw_rows) or {row['id'] for row in report['components']} != raw_rows.keys():
        raise ValueError('Selected runtime graph changed after inspection')
    if any(any(row.get(key) != value for key, value in raw_rows[row['id']].items()) for row in report['components']):
        raise ValueError('Selected component provenance changed after inspection')

    def checked(relative, expected_hash):
        path = root / relative
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()) or digest(path) != expected_hash:
            raise ValueError('Retained license/metadata identity mismatch')
        return path

    def original_notice(notice):
        path = checked(notice['text_path'], notice['text_sha256'])
        text_bytes(bounded(path))
        return {'path': notice['text_path'], 'sha256': notice['text_sha256'], 'origin': notice}

    def supplement_notice(record):
        reference = record['file']
        path = checked(reference['path'], reference['sha256'])
        if path.stat().st_size != reference['bytes']:
            raise ValueError('Supplement text size differs')
        text_bytes(bounded(path))
        origin = {key: record[key] for key in ('kind', 'source_url', 'license_id', 'engine_revision', 'source_archive_sha256', 'archive_entry', 'sdk_pointer_sha256') if key in record}
        return {'path': reference['path'], 'sha256': reference['sha256'], 'origin': origin}

    lock_bytes = bounded(source_root / 'pubspec.lock')
    if hashlib.sha256(lock_bytes).hexdigest() != runtime['pubspec_lock']['sha256'] or bounded(root / 'metadata/pubspec.lock') != lock_bytes:
        raise ValueError('Producer pub lock differs from exact corresponding source')
    lock = lock_bytes.decode('utf-8-sig')
    repository_license = hashlib.sha256(bounded(source_root / 'LICENSE')).hexdigest()
    root_notices = [original_notice(notice) for notice in report['project_notices'] if notice['text_sha256'] == repository_license]
    if not root_notices:
        raise ValueError('Repository license is not bound to exact source')
    packages = runtime.get('packages', [])
    if len(packages) != 5 or len({package['artifact_path'] for package in packages}) != 5 or sum(package['artifact_path'].endswith('.apk') for package in packages) != 4 or sum(package['artifact_path'].endswith('.aab') for package in packages) != 1:
        raise ValueError('Require all five exact release package bindings')
    for package in packages:
        path = pathlib.PurePosixPath(package['artifact_path'])
        matches = [file for file in package_root.rglob(path.name) if file.is_file()]
        if path.is_absolute() or '..' in path.parts or path.suffix not in ('.apk', '.aab') or len(matches) != 1 or matches[0].is_symlink() or not matches[0].resolve().is_relative_to(package_root.resolve()) or matches[0].stat().st_size != package['bytes'] or digest(matches[0]) != package['sha256']:
            raise ValueError('Runtime inventory is not bound to exact collected release packages')

    standard = [record for record in supplements['records'] if record['kind'] == 'declared_standard_license']
    if len(standard) != 1 or standard[0]['source_url'] != APACHE_URL or standard[0]['file']['sha256'] != APACHE_SHA256:
        raise ValueError('Missing reviewed canonical Apache2 text')
    apache_text = supplement_notice(standard[0])
    inherited = {record['component_id']: record for record in supplements['records'] if record['kind'] == 'inherited_pom'}
    engine_records = [record for record in supplements['records'] if record['kind'] == 'flutter_engine_notice']
    engine_texts = [supplement_notice(record) for record in engine_records]
    rows, unresolved, components = [], [], []
    selected_ids = {row['id'] for row in report['components']}
    for row in report['components']:
        notices = [original_notice(notice) for notice in row.get('extracted_notices', [])]
        full = []
        basis, license_name, purl, version = '', '', None, row.get('version', expected_commit)
        try:
            if row['kind'] == 'maven':
                if row['id'] != f"maven:{row['group']}:{row['name']}:{row['version']}":
                    raise ValueError('Maven coordinate identity differs')
                purl = f"pkg:maven/{quote(row['group'], safe='')}/{quote(row['name'], safe='')}@{quote(row['version'], safe='')}"
                declarations = []
                for pom in row.get('declared_pom_licenses', []):
                    declarations.extend(pom_licenses(checked(pom['pom_path'], pom['retained_input']['sha256'])))
                if not declarations and row['id'] in inherited:
                    parent = inherited[row['id']]
                    if not any(pom['retained_input']['sha256'] == parent['child_pom']['sha256'] and pom_parent(checked(pom['pom_path'], pom['retained_input']['sha256'])) == parent['parent'] for pom in row['declared_pom_licenses']):
                        raise ValueError('Inherited parent declaration is not version-bound')
                    declarations = pom_licenses(checked(parent['file']['path'], parent['file']['sha256']))
                if len(declarations) == 1 and declarations[0]['url'] in APACHE_DECLARATIONS and row['id'] in standard[0]['component_ids']:
                    full = [apache_text]
                    basis, license_name = 'exact version POM declaration (direct or inherited), original canonical full text', 'Apache-2.0'
                elif len(declarations) == 1 and declarations[0]['name'] == 'BSD-3-Clause':
                    full = [notice for notice in notices if 'LICENSE' in notice['origin'].get('archive_entry', '').upper() and b'Redistribution and use' in bounded(root / notice['path']) and b'THIS SOFTWARE IS PROVIDED' in bounded(root / notice['path'])]
                    basis, license_name = 'original selected binary/source archive license body; no generic BSD template', 'BSD-3-Clause'
                elif row['group'] == 'io.flutter':
                    matches = []
                    for record, text in zip(engine_records, engine_texts):
                        uri = f"https://storage.googleapis.com/flutter_infra_release/flutter/{record['engine_revision']}/sky_engine.zip"
                        pointers = [notice for notice in report['sdk_notices'] if notice['text_sha256'] == record['sdk_pointer_sha256'] and uri.encode() in bounded(checked(notice['text_path'], notice['text_sha256']))]
                        if row['id'] in record['component_ids'] and row['version'] == '1.0.0-' + record['engine_revision'] and record['engine_revision'] == report['flutter_sdk']['engine_revision'] == report['flutter_sdk']['engine_stamp'] and record['source_url'] == uri and re.fullmatch(r'[0-9a-f]{64}', record['source_archive_sha256']) and pointers:
                            matches.append((record, text))
                    full = [text for _, text in matches]
                    basis, license_name = 'exact SDK-engine-revision official combined license and third-party notices', 'Flutter engine combined licenses (original full text)'
            elif row['kind'] == 'project':
                plugin = row.get('pub_plugin')
                if plugin:
                    spec = bounded(checked('metadata/' + plugin['pubspec']['sha256'] + '.pubspec.yaml', plugin['pubspec']['sha256'])).decode('utf-8-sig')
                    name, version = scalar(spec, 'name'), scalar(spec, 'version')
                    locked = locked_plugin(lock, name)
                    if name != plugin['name'] or version != locked['version']:
                        raise ValueError('Selected pub plugin version differs from locked source')
                    purl = f"pkg:pub/{quote(name, safe='')}@{quote(version, safe='')}"
                    if plugin['provenance_kind'] == 'repository_project' and locked['source'] == 'path':
                        project = source_root / locked['path']
                        if not project.resolve().is_relative_to(source_root.resolve()) or digest(project / 'pubspec.yaml') != plugin['pubspec']['sha256']:
                            raise ValueError('Local project differs from exact source tree')
                        full = root_notices
                        basis = 'exact repository project/pubspec and inherited root license; nested third-party notices retained'
                    elif plugin['provenance_kind'] == 'pub_package' and locked['source'] == 'hosted':
                        full = [notice for notice in notices if notice['origin'].get('role') == 'pub_plugin' and len(pathlib.PurePosixPath(notice['origin']['source_relative_path']).parts) == 1 and pathlib.PurePosixPath(notice['origin']['source_relative_path']).name.upper().startswith(('LICENSE', 'COPYING'))]
                        basis = 'exact locked hosted package/version/archive checksum and original root license'
                    license_name = 'Original upstream package license: ' + name
                elif row.get('project_source') == 'this_repository':
                    full = root_notices
                    basis, license_name = 'exact corresponding repository root license', 'Repository GPL license (original text)'
            if not full:
                raise ValueError('No verified full applicable primary license body')
            if set(row.get('dependencies', [])) - selected_ids:
                raise ValueError('Selected dependency graph contains unrecorded components')
        except ValueError as error:
            unresolved.append({'id': row['id'], 'reason': str(error)})
        rows.append({'id': row['id'], 'basis': basis, 'full_license_texts': full, 'all_original_notices': notices,
                     'artifact_inputs': row.get('artifacts', []), 'published_artifacts': row.get('published_artifacts', []),
                     'no_resolved_classpath_binary': not bool(row.get('artifacts') or row.get('published_artifacts'))})
        hashes = sorted({entry.get('file', entry)['sha256'] for key in ('artifacts', 'published_artifacts') for entry in row.get(key, [])})
        component = {'bom-ref': row['id'], 'type': 'application' if row.get('project_source') == 'this_repository' else 'library',
                     'name': row.get('name', row['id']), 'version': version,
                     'properties': [{'name': 'yasomi:full-license-texts', 'value': json.dumps(full)},
                                    {'name': 'yasomi:runtime-inputs', 'value': json.dumps(rows[-1]['artifact_inputs'])},
                                    {'name': 'yasomi:coverage-basis', 'value': basis}]}
        if row.get('group'): component['group'] = row['group']
        if purl: component['purl'] = purl
        if hashes: component['hashes'] = [{'alg': 'SHA-256', 'content': value} for value in hashes]
        if license_name: component['licenses'] = [{'license': {'id' if license_name in ('Apache-2.0', 'BSD-3-Clause') else 'name': license_name}}]
        component['properties'].append({'name': 'yasomi:no-resolved-classpath-binary', 'value': str(rows[-1]['no_resolved_classpath_binary']).lower()})
        components.append(component)
    for path in [root, *root.rglob('*')]:
        if path.is_symlink() or path.is_junction():
            raise ValueError('Coverage evidence may not contain links')
    shutil.copytree(root, output)
    result = {'schema': 1, 'source_commit': expected_commit, 'production_release': False,
              'scope': 'Selected releaseRuntimeClasspath graph including metadata-only/BOM nodes; Cargo, Dart and OS inventories remain separate',
              'full_text_coverage_verified': not unresolved, 'source_bindings_verified': True, 'package_bindings_verified': True,
              'selected_component_count': len(rows), 'unresolved': unresolved, 'components': rows,
              'packages': packages, 'os_provided': report.get('os_provided', [])}
    (output / 'coverage.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    sbom = {'bomFormat': 'CycloneDX', 'specVersion': '1.6', 'serialNumber': 'urn:uuid:' + str(uuid.uuid4()), 'version': 1,
            'metadata': {'timestamp': datetime.datetime.now(datetime.timezone.utc).isoformat().replace('+00:00', 'Z'),
                         'properties': [{'name': 'yasomi:source-commit', 'value': expected_commit}, {'name': 'yasomi:scope', 'value': result['scope']},
                                        {'name': 'yasomi:os-provided-components', 'value': json.dumps(result['os_provided'])}]},
            'components': components, 'dependencies': [{'ref': row['id'], 'dependsOn': row.get('dependencies', [])} for row in report['components']]}
    (output / 'android-runtime-dependencies.cdx.json').write_text(json.dumps(sbom, indent=2), encoding='utf-8')
    return result


if __name__ == '__main__':
    if os.environ.get('GITHUB_ACTIONS') != 'true': raise SystemExit('Hosted Android runtime coverage only')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('review', type=pathlib.Path)
    parser.add_argument('output', type=pathlib.Path)
    parser.add_argument('commit')
    parser.add_argument('source_root', type=pathlib.Path)
    parser.add_argument('package_root', type=pathlib.Path)
    arguments = parser.parse_args()
    result = cover(arguments.review, arguments.output, arguments.commit, arguments.source_root, arguments.package_root)
    if not result['full_text_coverage_verified']:
        raise SystemExit('Selected Android runtime license coverage is incomplete; see coverage.json')
