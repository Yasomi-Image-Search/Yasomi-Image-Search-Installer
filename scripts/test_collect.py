import unittest
from collect import validate_run, normalize_native
import pathlib
import tempfile

class CollectionTests(unittest.TestCase):
    def test_normalizes_actual_native_ci_layout_and_rejects_conflict(self):
        with tempfile.TemporaryDirectory() as name:
            root = pathlib.Path(name)
            nested = root / 'target/release/yasomi-desktop'
            nested.parent.mkdir(parents=True)
            nested.write_bytes(b'actual artifact bytes')
            normalize_native(root)
            self.assertEqual((root / 'yasomi-desktop').read_bytes(), b'actual artifact bytes')
            self.assertFalse((root / 'target').exists())
            nested.parent.mkdir(parents=True)
            nested.write_bytes(b'conflicting artifact')
            with self.assertRaises(ValueError):
                normalize_native(root)

    def test_exact_successful_trusted_revision_required(self):
        commit = 'a' * 40
        metadata = dict(status='completed', conclusion='success', head_sha=commit, event='push')
        validate_run(metadata, commit)
        for field, value in [('status', 'in_progress'), ('conclusion', 'failure'),
                             ('head_sha', 'b' * 40), ('event', 'pull_request')]:
            with self.assertRaises(ValueError):
                validate_run(dict(metadata, **{field: value}), commit)
        with self.assertRaises(ValueError):
            validate_run(metadata, 'main')

if __name__ == '__main__':
    unittest.main()
