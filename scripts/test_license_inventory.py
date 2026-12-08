import json
import pathlib
import tempfile
import unittest
from unittest.mock import patch
from license_inventory import collect


class LicenseInventoryTests(unittest.TestCase):
    def test_target_inventory_excludes_unresolved_platform_packages(self):
        with tempfile.TemporaryDirectory() as name:
            root = pathlib.Path(name)
            packages = []
            for package in ('windows-package', 'other-platform'):
                crate = root / package
                crate.mkdir()
                (crate / 'LICENSE').write_text('notice', encoding='utf-8')
                packages.append(dict(id=package, name=package, version='1.0.0', manifest_path=str(crate / 'Cargo.toml'), license='MIT'))
            metadata = dict(packages=packages, resolve=dict(nodes=[dict(id='windows-package')]))
            with patch('license_inventory.subprocess.check_output', return_value=json.dumps(metadata)) as command:
                collect(root / 'out', root / 'Cargo.toml', 'x86_64-pc-windows-msvc')
                self.assertIn('--filter-platform', command.call_args.args[0])
                self.assertIn(str((root / 'Cargo.toml').resolve()), command.call_args.args[0])
            self.assertTrue((root / 'out/windows-package-1.0.0/LICENSE').exists())
            self.assertFalse((root / 'out/other-platform-1.0.0').exists())

    def test_preserves_notices_without_reading_escaped_license_paths(self):
        with tempfile.TemporaryDirectory() as name:
            root = pathlib.Path(name)
            crate = root / 'crate'
            crate.mkdir()
            (crate / 'LICENSE-MIT').write_text('packaged notice', encoding='utf-8')
            (crate / '.cargo_vcs_info.json').write_text(json.dumps({'git': {'sha1': 'a' * 40}, 'path_in_vcs': 'crate'}), encoding='utf-8')
            (root / 'outside').write_text('not a crate notice', encoding='utf-8')
            metadata = {'packages': [{'name': 'fixture', 'version': '1.0.0', 'manifest_path': str(crate / 'Cargo.toml'),
                                      'license': 'MIT', 'source': 'fixture', 'repository': 'https://example.invalid/project', 'license_file': '../outside'}]}
            with patch('license_inventory.subprocess.check_output', return_value=json.dumps(metadata)):
                collect(root / 'out')
            self.assertEqual((root / 'out/fixture-1.0.0/LICENSE-MIT').read_text(), 'packaged notice')
            self.assertFalse((root / 'out/fixture-1.0.0/outside').exists())
            inventory = json.loads((root / 'out/inventory.json').read_text())
            self.assertEqual(inventory[0]['notices'], ['LICENSE-MIT'])
            self.assertEqual(inventory[0]['repository'], 'https://example.invalid/project')
            self.assertEqual(inventory[0]['packaged_vcs']['git']['sha1'], 'a' * 40)


if __name__ == '__main__':
    unittest.main()
