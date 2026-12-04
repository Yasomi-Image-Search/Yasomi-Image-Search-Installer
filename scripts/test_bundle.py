import pathlib
import json
import tempfile
import unittest
import zipfile
from bundle import bundle

class BundleTests(unittest.TestCase):
    def test_release_asset_names_distinguish_editions(self):
        with tempfile.TemporaryDirectory() as name:
            root = pathlib.Path(name)
            names = []
            for edition in ('rust', 'flutter'):
                payload = root / edition / 'payload'
                (payload / edition).mkdir(parents=True)
                (payload / edition / 'client.exe').write_bytes(b'client fixture')
                output = root / edition / 'output'
                bundle(payload, output, '0.1.0', 'windows', 'x86_64')
                names.append(next(output.glob('*.zip')).name)
            self.assertNotEqual(*names)
            self.assertIn('yasomi-rust-', names[0])
            self.assertIn('yasomi-flutter-', names[1])

    def test_bundle_contains_verified_payload(self):
        with tempfile.TemporaryDirectory() as name:
            root = pathlib.Path(name)
            (root / 'payload/rust').mkdir(parents=True)
            (root / 'payload/rust/yasomi.exe').write_bytes(b'test binary')
            manifest = bundle(root / 'payload', root / 'out', '0.1.0', 'windows', 'x86_64')
            self.assertEqual(manifest['files'][0]['bytes'], 11)
            self.assertEqual(manifest['files'][0]['edition'], 'rust')
            sbom = json.loads((root / 'out/payload.spdx.json').read_text(encoding='utf-8'))
            self.assertEqual(sbom['spdxVersion'], 'SPDX-2.3')
            self.assertEqual(sbom['files'][0]['checksums'][0]['checksumValue'], manifest['files'][0]['sha256'])
            with zipfile.ZipFile(next((root / 'out').glob('*.zip'))) as archive:
                self.assertEqual(archive.read('rust/yasomi.exe'), b'test binary')
            with self.assertRaises(ValueError):
                bundle(root / 'payload', root / 'out', '0.1.0', 'windows', 'x86_64')

    def test_rejects_empty_payload_and_unsafe_versions(self):
        with tempfile.TemporaryDirectory() as name:
            root = pathlib.Path(name)
            (root / 'payload').mkdir()
            with self.assertRaises(ValueError):
                bundle(root / 'payload', root / 'out', '0.1.0', 'linux', 'x86_64')
            with self.assertRaises(ValueError):
                bundle(root / 'payload', root / 'out', '../escape', 'linux', 'x86_64')

    def test_rejects_signing_keys_and_recursive_output(self):
        with tempfile.TemporaryDirectory() as name:
            root = pathlib.Path(name)
            payload = root / 'payload'
            (payload / 'rust').mkdir(parents=True)
            (payload / 'rust/publisher.key').write_text('never package private signing material')
            with self.assertRaises(ValueError):
                bundle(payload, root / 'out', '0.1.0', 'windows', 'x86_64')
            self.assertFalse((root / 'out').exists())
            with self.assertRaises(ValueError):
                bundle(payload, payload / 'out', '0.1.0', 'windows', 'x86_64')

if __name__ == '__main__':
    unittest.main()
