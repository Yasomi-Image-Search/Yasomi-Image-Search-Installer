import json
import hashlib
import pathlib
import tempfile
import unittest
from unittest.mock import patch
from license_inventory import collect
from selected_notices import review


class LicenseInventoryTests(unittest.TestCase):
    def test_target_host_union_retains_host_build_deps_and_deduplicates_identity(self):
        with tempfile.TemporaryDirectory() as name:
            root = pathlib.Path(name)
            packages = []
            for package in ('target-package', 'host-build-package', 'optional-package'):
                crate = root / package
                crate.mkdir()
                if package != 'optional-package':
                    (crate / 'LICENSE').write_text('Original full notice for ' + package, encoding='utf-8')
                packages.append(dict(id=package, name=package, version='1.0.0', manifest_path=str(crate / 'Cargo.toml'), source='registry+https://github.com/rust-lang/crates.io-index'))
            target_metadata = dict(packages=packages, resolve=dict(nodes=[dict(id='target-package')]))
            host_metadata = dict(packages=packages, resolve=dict(nodes=[dict(id=package['id']) for package in packages]))
            with patch('license_inventory.subprocess.check_output', side_effect=[json.dumps(target_metadata), json.dumps(host_metadata)]):
                collect(root / 'out', target='aarch64-linux-android', host='x86_64-unknown-linux-gnu')
            records = json.loads((root / 'out/inventory.json').read_text(encoding='utf-8'))
            self.assertEqual(len(records), 3)
            scope = json.loads((root / 'out/graph-scope.json').read_text(encoding='utf-8'))
            self.assertEqual(scope['requested_target'], 'aarch64-linux-android')
            self.assertEqual(scope['actual_build_host'], 'x86_64-unknown-linux-gnu')
            report = review(records, 'target-package v1.0.0\nhost-build-package v1.0.0\n')
            self.assertFalse(report['unresolved_selected'])
            self.assertFalse(report['missing_inventory_records'])
            self.assertEqual([record['name'] for record in report['unresolved_nonselected']], ['optional-package'])

    def test_same_name_version_different_sources_keep_distinct_notice_bytes(self):
        with tempfile.TemporaryDirectory() as name:
            root = pathlib.Path(name)
            packages = []
            for commit in ('a' * 40, 'b' * 40):
                crate = root / commit
                crate.mkdir()
                (crate / 'LICENSE').write_text('Exact notice for ' + commit, encoding='utf-8')
                packages.append(dict(id='git#' + commit, name='shared', version='1.0.0', source='git+https://example.invalid/source#' + commit, manifest_path=str(crate / 'Cargo.toml')))
            with patch('license_inventory.subprocess.check_output', return_value=json.dumps({'packages': packages})):
                collect(root / 'out')
            records = json.loads((root / 'out/inventory.json').read_text(encoding='utf-8'))
            self.assertEqual(len({record['notice_directory'] for record in records}), 2)
            for record in records:
                data = (root / 'out' / record['notice_directory'] / 'LICENSE').read_bytes()
                self.assertEqual(data.decode(), 'Exact notice for ' + record['package_id'].split('#')[1])
                self.assertEqual(record['notice_sha256']['LICENSE'], hashlib.sha256(data).hexdigest())

    def test_reviewed_notice_requires_exact_registry_version_vcs_and_hash(self):
        with tempfile.TemporaryDirectory() as name:
            root = pathlib.Path(name)
            crate = root / 'crate'
            (crate / 'dart-sdk').mkdir(parents=True)
            (crate / 'dart-sdk/LICENSE').write_text('Independent BSD notice', encoding='utf-8')
            (crate / '.cargo_vcs_info.json').write_text(json.dumps({'git': {'sha1': 'a' * 40}}))
            supplements = root / 'supplements'
            supplements.mkdir()
            notice = b'Exact parent MIT notice'
            (supplements / 'MIT.txt').write_bytes(notice)
            manifest = {'packages': [{'name': 'fixture', 'version': '1.0.0', 'repository': 'https://example.invalid/project', 'vcs_revision': 'a' * 40, 'notices': [{'file': 'MIT.txt', 'sha256': hashlib.sha256(notice).hexdigest(), 'source_url': 'https://example.invalid/pinned/LICENSE'}]}]}
            (supplements / 'manifest.json').write_text(json.dumps(manifest))
            metadata = {'packages': [{'id': 'registry#fixture@1.0.0', 'name': 'fixture', 'version': '1.0.0', 'manifest_path': str(crate / 'Cargo.toml'), 'repository': 'https://example.invalid/project', 'source': 'registry+https://github.com/rust-lang/crates.io-index'}]}
            with patch('license_inventory.SUPPLEMENT_ROOT', supplements), patch('license_inventory.subprocess.check_output', return_value=json.dumps(metadata)):
                collect(root / 'valid')
                record = json.loads((root / 'valid/inventory.json').read_text())[0]
                self.assertFalse(record['manual_review_required'])
                self.assertEqual((root / 'valid/fixture-1.0.0/dart-sdk/LICENSE').read_text(), 'Independent BSD notice')
                self.assertEqual((root / 'valid/fixture-1.0.0/reviewed-upstream/MIT.txt').read_bytes(), notice)
                (crate / '.cargo_vcs_info.json').write_text(json.dumps({'git': {'sha1': 'b' * 40}}))
                collect(root / 'different-vcs')
                other = json.loads((root / 'different-vcs/inventory.json').read_text())[0]
                self.assertTrue(other['manual_review_required'])
                self.assertNotIn('supplemental_notice_sources', other)
                (crate / '.cargo_vcs_info.json').write_text(json.dumps({'git': {'sha1': 'a' * 40}}))
                (supplements / 'MIT.txt').write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError, 'checksum mismatch'):
                    collect(root / 'bad-hash')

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
                collect(root / 'out', root / 'Cargo.toml', 'x86_64-pc-windows-msvc', host='x86_64-pc-windows-msvc')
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
            metadata = {'packages': [{'id': 'registry#fixture@1.0.0', 'name': 'fixture', 'version': '1.0.0', 'manifest_path': str(crate / 'Cargo.toml'),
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
