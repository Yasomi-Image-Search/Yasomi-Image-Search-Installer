import unittest
from collect import validate_run, normalize_native, stage_bundle
import pathlib
import tempfile

class CollectionTests(unittest.TestCase):
    def test_preserves_complete_nested_flutter_bundle(self):
        with tempfile.TemporaryDirectory() as name:
            root = pathlib.Path(name)
            payload = root / 'artifact'
            bundle = payload / 'windows/x64/runner/Release'
            (bundle / 'data').mkdir(parents=True)
            (bundle / 'yasomi_desktop.exe').write_bytes(b'host fixture')
            (bundle / 'flutter_windows.dll').write_bytes(b'runtime fixture')
            (bundle / 'data/app.so').write_bytes(b'app fixture')
            stage_bundle('flutter', payload, root / 'staged')
            self.assertEqual((root / 'staged/data/app.so').read_bytes(), b'app fixture')
            self.assertEqual((root / 'staged/flutter_windows.dll').read_bytes(), b'runtime fixture')
            (payload / 'yasomi_desktop.exe').write_bytes(b'ambiguous host')
            with self.assertRaises(ValueError):
                stage_bundle('flutter', payload, root / 'ambiguous')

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
