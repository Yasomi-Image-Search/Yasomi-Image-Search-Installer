import hashlib
import json
import pathlib
import tempfile
import unittest
import zipfile
from android_runtime_review import review


def reference(root, name, data):
    (root / name).write_bytes(data)
    return {'path': name, 'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)}


class RuntimeReviewTests(unittest.TestCase):
    def test_exact_inputs_are_retained_without_claiming_full_coverage(self):
        with tempfile.TemporaryDirectory() as name:
            root = pathlib.Path(name)
            path = root / 'selected.jar'
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr('META-INF/LICENSE', b'Original component license\r\n')
            binary = reference(root, path.name, path.read_bytes())
            pom = reference(root, 'selected.pom', b'<project><licenses><license><name>Apache-2.0</name><url>https://www.apache.org/licenses/LICENSE-2.0.txt</url></license></licenses></project>')
            lock = reference(root, 'pubspec.lock', b'packages: {}\n')
            component = {'id': 'maven:fixture:selected:1.0.0', 'kind': 'maven', 'group': 'fixture', 'name': 'selected', 'version': '1.0.0',
                         'artifacts': [{'file': binary}], 'published_artifacts': [{'file': binary}], 'pom_artifacts': [pom]}
            inventory = {'schema': 1, 'source_commit': 'a' * 40, 'configuration': 'releaseRuntimeClasspath', 'components': [component], 'pubspec_lock': lock}
            (root / 'runtime.json').write_text(json.dumps(inventory), encoding='utf-8')
            report = review(root, root / 'review', 'a' * 40)
            self.assertFalse(report['full_text_coverage_verified'])
            self.assertEqual(report['verified_distinct_input_count'], 3)
            notice = report['components'][0]['extracted_notices'][0]
            self.assertEqual((root / 'review' / notice['text_path']).read_bytes(), b'Original component license\r\n')
            self.assertEqual(report['components'][0]['declared_pom_licenses'][0]['licenses'][0]['name'], 'Apache-2.0')
            with self.assertRaisesRegex(ValueError, 'exact source-bound'):
                review(root, root / 'wrong-source', 'b' * 40)
            inventory['components'].append(component)
            (root / 'runtime.json').write_text(json.dumps(inventory), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'ambiguous'):
                review(root, root / 'duplicate', 'a' * 40)
