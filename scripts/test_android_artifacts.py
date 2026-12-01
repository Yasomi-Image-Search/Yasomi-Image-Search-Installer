import pathlib
import tempfile
import unittest
import zipfile
from android_artifacts import package, inspect


class AndroidArtifactTests(unittest.TestCase):
    def test_inventory_preserves_archive_and_reports_actual_abis(self):
        with tempfile.TemporaryDirectory() as name:
            root = pathlib.Path(name)
            source = root / 'build'
            source.mkdir()
            artifact = source / 'app-arm64-v8a-release.apk'
            with zipfile.ZipFile(artifact, 'w') as archive:
                archive.writestr('AndroidManifest.xml', b'manifest fixture')
                archive.writestr('lib/arm64-v8a/libyasomi_native.so', b'ELF fixture')
            result = package(source, root / 'release', '0.1.0')
            entry = result['assets'][0]
            self.assertEqual(entry['abis'], ['arm64-v8a'])
            self.assertEqual(entry['signing_status'], 'unverified')
            self.assertEqual((root / 'release' / entry['file']).read_bytes(), artifact.read_bytes())
            self.assertNotIn('universal', entry['file'])

    def test_rejects_missing_engine_and_traversal(self):
        with tempfile.TemporaryDirectory() as name:
            path = pathlib.Path(name) / 'bad.apk'
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr('AndroidManifest.xml', b'manifest')
            with self.assertRaises(ValueError):
                inspect(path)
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr('../escape', b'bad')
            with self.assertRaises(ValueError):
                inspect(path)


if __name__ == '__main__':
    unittest.main()
