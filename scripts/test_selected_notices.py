import unittest
import json
import pathlib
import subprocess
import sys
import tempfile
from selected_notices import review


def registry(name, complete):
    return {'name': name, 'version': '1.0.0', 'package_id': 'registry#' + name,
            'source': 'registry+https://github.com/rust-lang/crates.io-index',
            'manual_review_required': not complete}


class SelectedNoticesTests(unittest.TestCase):
    def test_command_fails_selected_gap_but_allows_optional_gap_and_complete_tree(self):
        for selected_complete, optional_complete, expected in [(False, True, 1), (True, False, 0), (True, True, 0)]:
            with tempfile.TemporaryDirectory() as directory:
                root = pathlib.Path(directory)
                (root / 'inventory.json').write_text(json.dumps([registry('selected', selected_complete), registry('optional', optional_complete)]), encoding='utf-8')
                (root / 'release-tree.txt').write_text('selected v1.0.0\n', encoding='utf-8')
                result = subprocess.run([sys.executable, str(pathlib.Path(__file__).with_name('selected_notices.py')), str(root), 'x86_64-unknown-linux-gnu'], capture_output=True)
                self.assertEqual(result.returncode, expected, result.stderr.decode())
                report = json.loads((root / 'selected-release-notices.json').read_text(encoding='utf-8'))
                self.assertEqual(report['target'], 'x86_64-unknown-linux-gnu')

    def test_selected_missing_body_and_optional_gaps_stay_distinct(self):
        inventory = [registry('app', True), registry('nested-sdk-only', False), registry('optional', False)]
        report = review(inventory, 'app v1.0.0\n[build-dependencies]\nnested-sdk-only v1.0.0\napp v1.0.0 (*)\n')
        self.assertEqual(report['selected_package_count'], 2)
        self.assertEqual([record['name'] for record in report['unresolved_selected']], ['nested-sdk-only'])
        self.assertEqual([record['name'] for record in report['unresolved_nonselected']], ['optional'])
        self.assertEqual(len(review(inventory, 'absent v3.0.0\n')['missing_inventory_records']), 1)
        full = review(inventory, 'app v1.0.0\n')
        self.assertFalse(full['unresolved_selected'])
        self.assertFalse(full['missing_inventory_records'])
        with self.assertRaises(ValueError):
            review(inventory, 'unrecognized output\n')

    def test_same_name_version_different_git_refs_require_selected_identity(self):
        url = 'https://example.invalid/source?rev='
        records = [dict(registry('shared', complete), source=f'git+{url}{commit}#{commit}', package_id='git#' + commit)
                   for commit, complete in [('a' * 40, True), ('b' * 40, False)]]
        selected = review(records, f'shared v1.0.0 ({url}{"b" * 40}#{"b" * 8})\n')
        self.assertEqual(selected['unresolved_selected'][0]['package_id'], 'git#' + 'b' * 40)
        mismatch = review(records, f'shared v1.0.0 ({url}{"a" * 40}#{"b" * 8})\n')
        self.assertTrue(mismatch['missing_inventory_records'])

    def test_local_package_is_bound_to_its_actual_manifest_directory(self):
        record = dict(registry('local', True), source=None, manifest_path='/source/exact/Cargo.toml', package_id='path#exact')
        self.assertEqual(review([record], 'local v1.0.0 (/source/exact)\n')['selected_package_count'], 1)
        self.assertTrue(review([record], 'local v1.0.0 (/source/other)\n')['missing_inventory_records'])
