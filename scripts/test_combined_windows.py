import json
import pathlib
import tempfile
import unittest

from bundle import bundle
from combined_windows import verify_payload


class CombinedWindowsTests(unittest.TestCase):
    def test_exact_candidate_accepts_the_payload_and_rejects_modified_or_extra_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp).resolve()
            payload = root / 'input' / 'rust'
            payload.mkdir(parents=True)
            (payload / 'yasomi-desktop.exe').write_bytes(b'desktop')
            (payload / 'yasomi-setup.exe').write_bytes(b'setup')
            candidate = root / 'candidate'
            bundle(root / 'input', candidate, '0.1.0', 'windows', 'x86_64')
            self.assertEqual(len(verify_payload(candidate, 'rust', '0.1.0')), 2)

            executable = candidate / 'payload/rust/yasomi-desktop.exe'
            executable.write_bytes(b'Desktop')
            with self.assertRaisesRegex(ValueError, 'Payload bytes differ'):
                verify_payload(candidate, 'rust', '0.1.0')
            executable.write_bytes(b'desktop')
            (executable.parent / 'extra.dll').write_bytes(b'extra')
            with self.assertRaisesRegex(ValueError, 'Payload bytes differ'):
                verify_payload(candidate, 'rust', '0.1.0')

    def test_manifest_cannot_relabel_another_edition(self):
        with tempfile.TemporaryDirectory() as temp:
            candidate = pathlib.Path(temp)
            manifest = {
                'schema': 1, 'version': '0.1.0', 'platform': 'windows',
                'architecture': 'x86_64',
                'files': [{'edition': 'flutter', 'path': 'rust/yasomi-desktop.exe'}],
            }
            (candidate / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Unexpected or duplicate entry'):
                verify_payload(candidate, 'rust', '0.1.0')
