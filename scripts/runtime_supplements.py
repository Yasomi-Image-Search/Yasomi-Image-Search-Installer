"""Resolve only version-bound publisher-declared runtime license sources on Actions."""
import hashlib
import io
import json
import os
import pathlib
import re
import sys
import urllib.parse
import urllib.request
import zipfile
from runtime_notices import MAX_TEXT, pom_licenses, pom_parent, text_bytes

APACHE_URL = 'https://www.apache.org/licenses/LICENSE-2.0.txt'
APACHE_DECLARATIONS = {APACHE_URL, 'http://www.apache.org/licenses/LICENSE-2.0.txt'}
RETAINED_PARENT_URL = ('https://repo.maven.apache.org/maven2/com/google/guava/guava-parent/'
                       '26.0-android/guava-parent-26.0-android.pom')
RETAINED_PARENT_SHA256 = 'f8698ab46ca996ce889c1afc8ca4f25eb8ac6b034dc898d4583742360016cc04'
RETAINED_PARENT_PATH = pathlib.Path(__file__).resolve().parents[1] / 'docs/evidence/guava-parent-26.0-android.pom'


def publisher_url(url):
    allowed = {'www.apache.org', 'repo.maven.apache.org', 'storage.googleapis.com'}
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != 'https' or parsed.hostname not in allowed or parsed.username or parsed.password or parsed.port not in (None, 443):
        raise ValueError('License source must be an explicitly reviewed HTTPS publisher')


class PublisherRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        publisher_url(new_url)
        return super().redirect_request(request, response, code, message, headers, new_url)


def download(url, limit):
    publisher_url(url)
    opener = urllib.request.build_opener(PublisherRedirects())
    with opener.open(url, timeout=60) as response:
        publisher_url(response.geturl())
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError('Publisher license source exceeds the bound')
    return data


def resolve(root):
    report = json.loads((root / 'review.json').read_text(encoding='utf-8'))
    output = root / 'supplements'
    output.mkdir(exist_ok=False)
    records = []

    def retain(data, suffix):
        digest = hashlib.sha256(data).hexdigest()
        name = digest + suffix
        (output / name).write_bytes(data)
        return {'path': 'supplements/' + name, 'sha256': digest, 'bytes': len(data)}

    def apache_declared(component):
        return any(license['url'] in APACHE_DECLARATIONS for pom in component.get('declared_pom_licenses', []) for license in pom['licenses'])

    apache_components = [component['id'] for component in report['components'] if apache_declared(component)]
    for component in report['components']:
        if component.get('kind') != 'maven' or component.get('group') == 'io.flutter' or any(pom['licenses'] for pom in component.get('declared_pom_licenses', [])):
            continue
        for pom in component.get('declared_pom_licenses', []):
            path = root / pom['pom_path']
            if not path.resolve().is_relative_to(root.resolve()) or path.stat().st_size > 2 * 1024**2 or hashlib.sha256(path.read_bytes()).hexdigest() != pom['retained_input']['sha256']:
                raise ValueError('Retained child POM identity mismatch')
            parent = pom_parent(path)
            if parent is None:
                continue
            group, name, version = (parent[key] for key in ('groupId', 'artifactId', 'version'))
            url = f'https://repo.maven.apache.org/maven2/{group.replace(".", "/")}/{name}/{version}/{name}-{version}.pom'
            retained = url == RETAINED_PARENT_URL
            if retained:
                # Previously obtained from this exact publisher URL in hosted run 49099978382.
                if RETAINED_PARENT_PATH.stat().st_size != 10180:
                    raise ValueError('Retained parent POM size mismatch')
                body = RETAINED_PARENT_PATH.read_bytes()
                if hashlib.sha256(body).hexdigest() != RETAINED_PARENT_SHA256:
                    raise ValueError('Retained parent POM identity mismatch')
            else:
                body = download(url, 2 * 1024**2)
            reference = retain(body, '.pom')
            declarations = pom_licenses(root / reference['path'])
            records.append({'kind': 'inherited_pom', 'component_id': component['id'], 'child_pom': pom['retained_input'],
                            'parent': parent, 'source_url': url, 'file': reference, 'declared_licenses': declarations,
                            'retained_from_run': 49099978382 if retained else None})
            if any(license['url'] in APACHE_DECLARATIONS for license in declarations):
                apache_components.append(component['id'])
    if apache_components:
        body = text_bytes(download(APACHE_URL, 64 * 1024))
        if b'Version 2.0, January 2004' not in body or b'END OF TERMS AND CONDITIONS' not in body:
            raise ValueError('Publisher response is not the complete declared Apache2 license')
        records.append({'kind': 'declared_standard_license', 'license_id': 'Apache-2.0', 'source_url': APACHE_URL,
                        'declared_urls': sorted(APACHE_DECLARATIONS), 'component_ids': sorted(set(apache_components)), 'file': retain(body, '.txt')})
    flutter = [component for component in report['components'] if component.get('group') == 'io.flutter']
    if flutter:
        sdk = report['flutter_sdk']
        engine = sdk['engine_revision']
        if not re.fullmatch(r'[0-9a-f]{40}', engine) or sdk['engine_stamp'] != engine or any(component['version'] != '1.0.0-' + engine for component in flutter):
            raise ValueError('Flutter runtime and SDK engine identities differ')
        url = f'https://storage.googleapis.com/flutter_infra_release/flutter/{engine}/sky_engine.zip'
        pointers = [notice for notice in report['sdk_notices'] if url in (root / notice['text_path']).read_text(encoding='utf-8')]
        if not pointers:
            raise ValueError('Exact SDK notice does not declare this engine license bundle')
        archive = download(url, 64 * 1024**2)
        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
            entries = [entry for entry in bundle.infolist() if pathlib.PurePosixPath(entry.filename).name == 'LICENSE' and len(pathlib.PurePosixPath(entry.filename).parts) <= 2 and '..' not in pathlib.PurePosixPath(entry.filename).parts and not pathlib.PurePosixPath(entry.filename).is_absolute()]
            if len(entries) != 1 or entries[0].file_size > MAX_TEXT:
                raise ValueError('Engine license bundle has no unambiguous bounded root LICENSE')
            body = text_bytes(bundle.read(entries[0]))
        records.append({'kind': 'flutter_engine_notice', 'engine_revision': engine, 'source_url': url,
                        'source_archive_sha256': hashlib.sha256(archive).hexdigest(), 'archive_entry': entries[0].filename,
                        'sdk_pointer_sha256': pointers[0]['text_sha256'], 'component_ids': [component['id'] for component in flutter], 'file': retain(body, '.txt')})
    result = {'source_commit': report['source_commit'], 'full_text_coverage_verified': False, 'records': records}
    (output / 'provenance.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    return result


if __name__ == '__main__':
    if os.environ.get('GITHUB_ACTIONS') != 'true':
        raise SystemExit('Hosted license-source resolution only')
    resolve(pathlib.Path(sys.argv[1]))
