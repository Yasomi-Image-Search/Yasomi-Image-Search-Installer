import hashlib
import io
import pathlib
import tempfile
import unittest
import zipfile
from unittest.mock import MagicMock, patch
from runtime_notices import archive_notices, pom_licenses, retained_file


class RuntimeNoticesTests(unittest.TestCase):
    def test_utf16_internal_entities_cannot_bypass_the_dtd_guard(self):
        with tempfile.TemporaryDirectory() as name:
            path = pathlib.Path(name) / 'selected.pom'
            xml = '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE project [<!ENTITY injected "not permitted">]><project><name>&injected;</name></project>'
            for encoding in ('utf-16', 'utf-16-le', 'utf-16-be'):
                path.write_bytes(xml.encode(encoding))
                with self.assertRaisesRegex(ValueError, 'UTF-8'):
                    pom_licenses(path)

    def test_pom_read_is_bounded_before_allocating_the_entire_input(self):
        path = MagicMock()
        stream = path.open.return_value.__enter__.return_value
        stream.read.return_value = b' ' * (2 * 1024**2 + 1)
        with self.assertRaisesRegex(ValueError, 'large runtime POM'):
            pom_licenses(path)
        stream.read.assert_called_once_with(2 * 1024**2 + 1)

    def test_notice_budget_is_shared_across_entries_and_nested_archives(self):
        for nested in (False, True):
            with tempfile.TemporaryDirectory() as name:
                path = pathlib.Path(name) / 'selected.aar'
                child = io.BytesIO()
                with zipfile.ZipFile(child, 'w') as archive:
                    archive.writestr('NOTICE', b'second')
                with zipfile.ZipFile(path, 'w') as archive:
                    archive.writestr('LICENSE', b'first!')
                    archive.writestr('classes.jar' if nested else 'NOTICE', child.getvalue() if nested else b'second')
                with patch('runtime_notices.MAX_TOTAL_TEXT', 8):
                    with self.assertRaisesRegex(ValueError, 'Aggregate'):
                        archive_notices(path)

    def test_scoped_files_require_original_size_and_hash(self):
        with tempfile.TemporaryDirectory() as name:
            root = pathlib.Path(name)
            (root / 'input.jar').write_bytes(b'original')
            reference = {'path': 'input.jar', 'bytes': 8, 'sha256': hashlib.sha256(b'original').hexdigest()}
            self.assertEqual(retained_file(root, reference), root / 'input.jar')
            (root / 'input.jar').write_bytes(b'changed!')
            with self.assertRaisesRegex(ValueError, 'checksum'):
                retained_file(root, reference)
            with self.assertRaisesRegex(ValueError, 'Unsafe'):
                retained_file(root, dict(reference, path='../input.jar'))

    def test_aar_nested_jar_notices_preserve_exact_original_body(self):
        with tempfile.TemporaryDirectory() as name:
            nested = io.BytesIO()
            with zipfile.ZipFile(nested, 'w') as archive:
                archive.writestr('META-INF/NOTICE', b'Original nested notice\r\n')
            path = pathlib.Path(name) / 'selected.aar'
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr('classes.jar', nested.getvalue())
                archive.writestr('LICENSE.txt', b'Original full license\n')
                archive.writestr('META-INF/licenses/dependency.txt', b'Independent dependency terms\n')
            self.assertEqual(dict(archive_notices(path))['classes.jar!/META-INF/NOTICE'], b'Original nested notice\r\n')
            self.assertEqual(dict(archive_notices(path))['META-INF/licenses/dependency.txt'], b'Independent dependency terms\n')

    def test_pom_records_declared_license_urls_without_guessing_from_names(self):
        with tempfile.TemporaryDirectory() as name:
            path = pathlib.Path(name) / 'selected.pom'
            path.write_text('<project xmlns="http://maven.apache.org/POM/4.0.0"><licenses><license><name>Apache-2.0</name><url>https://www.apache.org/licenses/LICENSE-2.0.txt</url></license></licenses></project>', encoding='utf-8')
            self.assertEqual(pom_licenses(path)[0]['url'], 'https://www.apache.org/licenses/LICENSE-2.0.txt')
            path.write_text('<!DOCTYPE project><project/>', encoding='utf-8')
            with self.assertRaises(ValueError):
                pom_licenses(path)
