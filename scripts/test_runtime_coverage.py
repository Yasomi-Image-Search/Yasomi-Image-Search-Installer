import hashlib
import json
import pathlib
import tempfile
import unittest
from unittest.mock import patch
from runtime_coverage import cover, locked_plugin, scalar
from runtime_supplements import APACHE_URL


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fixture(base, declared=True):
    review, source, packages = [base / name for name in ('review', 'source', 'packages')]
    for path in (review / 'metadata', review / 'texts', review / 'supplements', source, packages): path.mkdir(parents=True, exist_ok=True)
    lock, own, standard = b'packages: {}\n', b'Original repository license fixture\n', b'Canonical Apache full text fixture\n'
    (source / 'pubspec.lock').write_bytes(lock)
    (review / 'metadata/pubspec.lock').write_bytes(lock)
    (source / 'LICENSE').write_bytes(own)
    (review / 'texts/own.txt').write_bytes(own)
    (review / 'supplements/apache.txt').write_bytes(standard)
    url = APACHE_URL if declared else ''
    pom = f'<project><licenses><license><name>Apache2</name><url>{url}</url></license></licenses></project>'.encode()
    (review / 'metadata/library.pom').write_bytes(pom)
    pom_ref = {'path': 'files/library.pom', 'sha256': sha(pom), 'bytes': len(pom)}
    library = {'id': 'maven:fixture:library:1.0.0', 'kind': 'maven', 'group': 'fixture', 'name': 'library', 'version': '1.0.0', 'dependencies': [], 'pom_artifacts': [pom_ref]}
    app = {'id': 'project::app', 'kind': 'project', 'project_source': 'this_repository', 'dependencies': [library['id']]}
    package_records = []
    for name in ('app-release.apk', 'app-arm64-v8a-release.apk', 'app-armeabi-v7a-release.apk', 'app-x86_64-release.apk', 'app-release.aab'):
        content = name.encode()
        (packages / name).write_bytes(content)
        package_records.append({'artifact_path': 'outputs/' + name, 'sha256': sha(content), 'bytes': len(content)})
    runtime = {'schema': 1, 'source_commit': 'a' * 40, 'configuration': 'releaseRuntimeClasspath', 'components': [app, library], 'pubspec_lock': {'sha256': sha(lock)}, 'packages': package_records}
    (review / 'runtime.json').write_text(json.dumps(runtime), encoding='utf-8')
    report = dict(runtime, components=[app, dict(library, declared_pom_licenses=[{'pom_path': 'metadata/library.pom', 'retained_input': pom_ref, 'licenses': [{'name': 'Apache2', 'url': url}]}])],
                  project_notices=[{'text_path': 'texts/own.txt', 'text_sha256': sha(own)}])
    (review / 'review.json').write_text(json.dumps(report), encoding='utf-8')
    supplement = {'kind': 'declared_standard_license', 'source_url': APACHE_URL, 'component_ids': [library['id']], 'file': {'path': 'supplements/apache.txt', 'sha256': sha(standard), 'bytes': len(standard)}}
    (review / 'supplements/provenance.json').write_text(json.dumps({'source_commit': 'a' * 40, 'records': [supplement]}), encoding='utf-8')
    return review, source, packages, sha(standard)


class RuntimeCoverageTests(unittest.TestCase):
    def test_selected_missing_body_fails_without_losing_component_or_sbom(self):
        for declared in (True, False):
            with tempfile.TemporaryDirectory() as name:
                base = pathlib.Path(name)
                review, source, packages, standard = fixture(base, declared)
                with patch('runtime_coverage.APACHE_SHA256', standard):
                    report = cover(review, base / 'coverage', 'a' * 40, source, packages)
                self.assertEqual(report['full_text_coverage_verified'], declared)
                self.assertEqual(report['selected_component_count'], 2)
                self.assertEqual(len(report['unresolved']), 0 if declared else 1)
                sbom = json.loads((base / 'coverage/android-runtime-dependencies.cdx.json').read_text(encoding='utf-8'))
                self.assertEqual({component['bom-ref'] for component in sbom['components']}, {'project::app', 'maven:fixture:library:1.0.0'})

    def test_changed_release_file_or_source_lock_cannot_reuse_runtime_metadata(self):
        for change in ('package', 'lock'):
            with tempfile.TemporaryDirectory() as name:
                base = pathlib.Path(name)
                review, source, packages, standard = fixture(base)
                ((packages / 'app-release.apk') if change == 'package' else (source / 'pubspec.lock')).write_bytes(b'changed')
                with self.assertRaises(ValueError):
                    cover(review, base / 'coverage', 'a' * 40, source, packages)

    def test_pub_identity_is_locked_and_unsupported_sources_are_not_guessed(self):
        lock = 'packages:\n  jni:\n    description:\n      sha256: "' + 'a' * 64 + '"\n      url: "https://pub.dev"\n    source: hosted\n    version: "0.15.0"\n'
        self.assertEqual(locked_plugin(lock, 'jni')['version'], '0.15.0')
        self.assertEqual(scalar('name: jni\r\nversion: "0.15.0"\r\n', 'version'), '0.15.0')
        with self.assertRaises(ValueError): locked_plugin(lock.replace('source: hosted', 'source: git'), 'jni')
