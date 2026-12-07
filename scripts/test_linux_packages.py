import json
import pathlib
import tarfile
import tempfile
import unittest
from linux_packages import prepare


class LinuxPackageTests(unittest.TestCase):
    def test_builds_real_format_inputs_from_matching_elf_fixture(self):
        with tempfile.TemporaryDirectory() as name:
            root = pathlib.Path(name)
            bundle = root / 'bundle'
            bundle.mkdir()
            # ELF header fixture tests packaging structure, not executable behavior.
            header = bytearray(64)
            header[:6] = b'\x7fELF\x02\x01'
            header[18:20] = (62).to_bytes(2, 'little')
            (bundle / 'yasomi-desktop').write_bytes(header + b'GLIBC_2.9\x00GLIBC_2.39')
            (bundle / 'native.so').write_bytes(header + b'GLIBC_2.43')
            out = root / 'out'
            tree = prepare(bundle, out, 'rust', '0.1.0', 'x86_64')
            self.assertTrue((tree / 'usr/bin/yasomi-rust').exists())
            self.assertIn('Architecture: amd64', (out / 'debian-control').read_text())
            self.assertIn('libc6 (>= 2.43)', (out / 'debian-control').read_text())
            with tarfile.open(out / 'rootfs.tar.gz') as archive:
                self.assertIn('usr/lib/yasomi-rust/yasomi-desktop', archive.getnames())
            flatpak = json.loads((out / 'org.yasomi.ImageSearch.Rust.json').read_text())
            self.assertIn('--socket=wayland', flatpak['finish-args'])
            self.assertNotIn('--filesystem=host', flatpak['finish-args'])
            self.assertEqual(flatpak['runtime-version'], '26.08')
            self.assertTrue((out / 'yasomi-rust.AppDir/AppRun').exists())
            self.assertTrue((tree / 'usr/share/icons/hicolor/256x256/apps/org.yasomi.ImageSearch.Rust.png').exists())
            self.assertIn('/usr/share/icons/hicolor/256x256/apps/org.yasomi.ImageSearch.Rust.png', (out / 'yasomi-rust.spec').read_text())

    def test_rejects_non_linux_and_wrong_architecture(self):
        with tempfile.TemporaryDirectory() as name:
            root = pathlib.Path(name)
            (root / 'bundle').mkdir()
            (root / 'bundle/yasomi-desktop').write_bytes(b'MZ-Windows executable')
            with self.assertRaises(ValueError):
                prepare(root / 'bundle', root / 'out', 'rust', '0.1.0', 'x86_64')
            self.assertFalse((root / 'out').exists())
            with self.assertRaises(ValueError):
                prepare(root / 'bundle', root / 'out', 'rust', '../bad', 'x86_64')


if __name__ == '__main__':
    unittest.main()
