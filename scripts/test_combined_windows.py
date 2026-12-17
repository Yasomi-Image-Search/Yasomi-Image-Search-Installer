import json
import pathlib
import tempfile
import unittest
import zipfile

from bundle import bundle
from combined_windows import expected_payload, extract_payload, inventory


class CombinedWindowsTests(unittest.TestCase):
    def test_archive_preserves_hidden_files_and_rejects_tampering(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp).resolve()
            payload = root / 'input' / 'rust'
            payload.mkdir(parents=True)
            (payload / 'yasomi-desktop.exe').write_bytes(b'desktop')
            (payload / 'yasomi-setup.exe').write_bytes(b'setup')
            (payload / '.license-marker').write_bytes(b'Notices retained')
            candidate = root / 'candidate'
            bundle(root / 'input', candidate, '0.1.0', 'windows', 'x86_64')
            expected = expected_payload(candidate, 'rust', '0.1.0')
            archive = next(candidate.glob('*.zip'))
            (candidate / 'payload/rust/.license-marker').unlink()
            self.assertNotEqual(inventory(candidate / 'payload'), expected)
            recovered = root / 'recovered'
            self.assertEqual(extract_payload(archive, recovered, 'rust', expected), expected)
            self.assertEqual((recovered / 'rust/.license-marker').read_bytes(), b'Notices retained')

            tampered = root / 'tampered.zip'
            with zipfile.ZipFile(archive) as source, zipfile.ZipFile(tampered, 'w') as target:
                for name in source.namelist():
                    target.writestr(name, b'Desktop' if name == 'rust/yasomi-desktop.exe' else source.read(name))
            with self.assertRaisesRegex(ValueError, 'Payload bytes differ'):
                extract_payload(tampered, root / 'rejected', 'rust', expected)
            with zipfile.ZipFile(tampered, 'a') as target:
                target.writestr('rust/../extra.dll', b'extra')
            with self.assertRaisesRegex(ValueError, 'ZIP paths differ'):
                extract_payload(tampered, root / 'dangerous', 'rust', expected)
            self.assertFalse((root / 'dangerous').exists())

    def test_manifest_cannot_relabel_another_edition(self):
        with tempfile.TemporaryDirectory() as temp:
            candidate = pathlib.Path(temp)
            manifest = {
                'schema': 1, 'version': '0.1.0', 'platform': 'windows',
                'architecture': 'x86_64',
                'files': [{'edition': 'flutter', 'path': 'rust/yasomi-desktop.exe',
                           'bytes': 1, 'sha256': '0' * 64}],
            }
            (candidate / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Unexpected or duplicate entry'):
                expected_payload(candidate, 'rust', '0.1.0')
