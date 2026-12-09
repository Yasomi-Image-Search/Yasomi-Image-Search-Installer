import pathlib
import tempfile
import unittest
import zipfile
from android_artifacts import package, inspect, cargo_targets


class AndroidArtifactTests(unittest.TestCase):
    def test_inventory_preserves_archive_and_reports_actual_abis(self):
        with tempfile.TemporaryDirectory() as name:
            root = pathlib.Path(name)
            source = root / 'build'
            source.mkdir()
            artifact = source / 'app-arm64-v8a-release.apk'
            with zipfile.ZipFile(artifact, 'w') as archive:
                archive.writestr('AndroidManifest.xml', b'manifest fixture')
                header = bytearray(20)
                header[:6] = b'\x7fELF\x02\x01'
                header[18:20] = (183).to_bytes(2, 'little')
                for library in ('libyasomi_native.so', 'libflutter.so', 'libapp.so'):
                    archive.writestr(f'lib/arm64-v8a/{library}', header)
            result = package(source, root / 'release', '0.1.0')
            entry = result['assets'][0]
            self.assertEqual(entry['abis'], ['arm64-v8a'])
            self.assertEqual(entry['signing_status'], 'unverified')
            self.assertEqual((root / 'release' / entry['file']).read_bytes(), artifact.read_bytes())
            self.assertNotIn('universal', entry['file'])
            self.assertEqual(cargo_targets(source), ['aarch64-linux-android'])

    def test_dependency_targets_cover_every_verified_archive_abi(self):
        with tempfile.TemporaryDirectory() as name:
            root = pathlib.Path(name)
            with self.assertRaisesRegex(ValueError, 'No verified'):
                cargo_targets(root)
            with zipfile.ZipFile(root / 'all.apk', 'w') as archive:
                archive.writestr('AndroidManifest.xml', b'manifest fixture')
                for abi, machine, elf_class in [('armeabi-v7a', 40, 1), ('arm64-v8a', 183, 2), ('x86', 3, 1), ('x86_64', 62, 2)]:
                    header = bytearray(20)
                    header[:6] = b'\x7fELF' + bytes([elf_class, 1])
                    header[18:20] = machine.to_bytes(2, 'little')
                    for library in ('libyasomi_native.so', 'libflutter.so', 'libapp.so'):
                        archive.writestr(f'lib/{abi}/{library}', header)
            self.assertEqual(cargo_targets(root), ['aarch64-linux-android', 'armv7-linux-androideabi', 'i686-linux-android', 'x86_64-linux-android'])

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

    def test_partial_engine_abi_or_wrong_elf_cannot_be_labeled_universal(self):
        with tempfile.TemporaryDirectory() as name:
            path = pathlib.Path(name) / 'partial.apk'
            for wrong_elf in (False, True):
                with zipfile.ZipFile(path, 'w') as archive:
                    archive.writestr('AndroidManifest.xml', b'manifest')
                    for abi, machine in [('armeabi-v7a', 40), ('arm64-v8a', 183), ('x86_64', 62)]:
                        header = bytearray(20)
                        header[:6] = b'\x7fELF' + bytes([1 if machine == 40 else 2, 1])
                        header[18:20] = machine.to_bytes(2, 'little')
                        for library in ('libyasomi_native.so', 'libflutter.so', 'libapp.so'):
                            if abi == 'arm64-v8a' and library == 'libyasomi_native.so':
                                if not wrong_elf:
                                    continue
                                header[18:20] = (62).to_bytes(2, 'little')
                            archive.writestr(f'lib/{abi}/{library}', header)
                with self.assertRaises(ValueError):
                    inspect(path)


if __name__ == '__main__':
    unittest.main()
