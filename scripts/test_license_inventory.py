import json
import pathlib
import tempfile
import unittest
from unittest.mock import patch
from license_inventory import collect


class LicenseInventoryTests(unittest.TestCase):
    def test_preserves_notices_without_reading_escaped_license_paths(self):
        with tempfile.TemporaryDirectory() as name:
            root = pathlib.Path(name)
            crate = root / 'crate'
            crate.mkdir()
            (crate / 'LICENSE-MIT').write_text('packaged notice', encoding='utf-8')
            (root / 'outside').write_text('not a crate notice', encoding='utf-8')
            metadata = {'packages': [{'name': 'fixture', 'version': '1.0.0', 'manifest_path': str(crate / 'Cargo.toml'),
                                      'license': 'MIT', 'source': 'fixture', 'license_file': '../outside'}]}
            with patch('license_inventory.subprocess.check_output', return_value=json.dumps(metadata)):
                collect(root / 'out')
            self.assertEqual((root / 'out/fixture-1.0.0/LICENSE-MIT').read_text(), 'packaged notice')
            self.assertFalse((root / 'out/fixture-1.0.0/outside').exists())
            inventory = json.loads((root / 'out/inventory.json').read_text())
            self.assertEqual(inventory[0]['notices'], ['LICENSE-MIT'])


if __name__ == '__main__':
    unittest.main()
