import hashlib
import json
import pathlib
import tempfile
import unittest
from unittest.mock import patch
from runtime_supplements import APACHE_URL, PublisherRedirects, publisher_url, resolve


class RuntimeSupplementTests(unittest.TestCase):
    def test_exact_parent_pom_binds_declared_standard_text_to_selected_version(self):
        with tempfile.TemporaryDirectory() as name:
            root = pathlib.Path(name)
            child = b'<project><parent><groupId>com.google.guava</groupId><artifactId>guava-parent</artifactId><version>26.0-android</version></parent></project>'
            (root / 'child.pom').write_bytes(child)
            license_text = b'Apache License\nVersion 2.0, January 2004\nFixture terms\nEND OF TERMS AND CONDITIONS\n'
            component = {'id': 'maven:com.google.guava:listenablefuture:1.0', 'kind': 'maven', 'group': 'com.google.guava',
                         'declared_pom_licenses': [{'pom_path': 'child.pom', 'retained_input': {'sha256': hashlib.sha256(child).hexdigest()}, 'licenses': []}]}
            (root / 'review.json').write_text(json.dumps({'source_commit': 'a' * 40, 'components': [component]}), encoding='utf-8')
            with patch('runtime_supplements.download', return_value=license_text) as fetch:
                report = resolve(root)
            self.assertFalse(report['full_text_coverage_verified'])
            inherited, standard = report['records']
            self.assertEqual(inherited['parent']['version'], '26.0-android')
            self.assertEqual(inherited['retained_from_run'], 49099978382)
            self.assertEqual(inherited['file']['sha256'], 'f8698ab46ca996ce889c1afc8ca4f25eb8ac6b034dc898d4583742360016cc04')
            self.assertEqual(standard['component_ids'], [component['id']])
            self.assertEqual((root / standard['file']['path']).read_bytes(), license_text)
            fetch.assert_called_once_with(APACHE_URL, 64 * 1024)

    def test_unreviewed_redirect_is_rejected_before_it_is_followed(self):
        for url in ('http://www.apache.org/license', 'https://example.invalid/license', 'https://user:pass@www.apache.org/license', 'https://www.apache.org:4444/license'):
            with self.assertRaises(ValueError):
                publisher_url(url)
        with self.assertRaises(ValueError):
            PublisherRedirects().redirect_request(None, None, 302, '', {}, 'https://example.invalid/license')
