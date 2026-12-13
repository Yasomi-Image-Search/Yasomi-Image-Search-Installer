import hashlib
import json
import pathlib
import tempfile
import unittest
import zipfile
from bootstrap_archive import TOOLS, build


class BootstrapArchiveTests(unittest.TestCase):
    def test_exact_tools_and_licenses_are_archived_without_private_keys(self):
        with tempfile.TemporaryDirectory() as name:
            root = pathlib.Path(name)
            payload = root / 'payload'
            (payload / 'dependency-notices').mkdir(parents=True)
            binary = bytearray(70)
            binary[:2] = b'MZ'
            binary[60:64] = (64).to_bytes(4, 'little')
            binary[64:70] = b'PE\0\0' + (0x8664).to_bytes(2, 'little')
            for tool in TOOLS: (payload / tool).write_bytes(binary)
            for file in ('LICENSE', 'FONT-OFL.txt'): (payload / file).write_text('Original notice fixture', encoding='utf-8')
            (payload / 'source-provenance.json').write_text(json.dumps({'commit': 'a' * 40}), encoding='utf-8')
            (payload / 'dependency-sbom.json').write_text('{}', encoding='utf-8')
            (payload / 'dependency-notices/selected-release-notices.json').write_text(json.dumps({'selected_package_count': 1, 'missing_inventory_records': [], 'unresolved_selected': []}), encoding='utf-8')
            evidence = [{'file': tool, 'status': 'NotSigned', 'sha256': hashlib.sha256(binary).hexdigest()} for tool in TOOLS]
            (payload / 'signing-evidence.json').write_text(json.dumps(evidence), encoding='utf-8')
            manifest = build(payload, root / 'out', '0.1.0')
            self.assertFalse(manifest['client_payload_included'])
            with zipfile.ZipFile(next((root / 'out').glob('*.zip'))) as archive:
                self.assertEqual(archive.read('yasomi-setup.exe'), binary)
                self.assertIn('dependency-notices/selected-release-notices.json', archive.namelist())
            (payload / 'private.pfx').write_bytes(b'never distribute')
            with self.assertRaisesRegex(ValueError, 'Signing keys'):
                build(payload, root / 'secret', '0.1.0')
            (payload / 'private.pfx').unlink()
            (payload / 'yasomi-update.exe').write_bytes(binary + b'changed')
            with self.assertRaisesRegex(ValueError, 'signing evidence'):
                build(payload, root / 'changed', '0.1.0')
