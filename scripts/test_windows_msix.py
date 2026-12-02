import pathlib
import struct
import tempfile
import unittest
import xml.etree.ElementTree as ET
from windows_msix import prepare, png_icon, FOUNDATION


class WindowsPackageTests(unittest.TestCase):
    def test_native_architecture_and_escaped_publisher_in_manifest(self):
        with tempfile.TemporaryDirectory() as name:
            root = pathlib.Path(name)
            bundle = root / 'bundle'
            bundle.mkdir()
            pe = bytearray(70)
            pe[:2] = b'MZ'
            pe[60:64] = (64).to_bytes(4, 'little')
            pe[64:70] = b'PE\0\0' + (0x8664).to_bytes(2, 'little')
            (bundle / 'yasomi-desktop.exe').write_bytes(pe)
            stage = prepare(bundle, root / 'out', 'rust', '0.1.0', 'x86_64', 'CN=Yasomi Development & Test')
            manifest = ET.parse(stage / 'AppxManifest.xml').getroot()
            identity = manifest.find(f'{{{FOUNDATION}}}Identity')
            self.assertEqual(identity.get('Publisher'), 'CN=Yasomi Development & Test')
            self.assertEqual(identity.get('Version'), '0.1.0.0')
            with self.assertRaises(ValueError):
                prepare(bundle, root / 'arm', 'rust', '0.1.0', 'aarch64', 'CN=Yasomi Development')

    def test_generated_brand_icon_has_correct_png_dimensions(self):
        icon = png_icon(44)
        self.assertTrue(icon.startswith(b'\x89PNG\r\n\x1a\n'))
        self.assertEqual(struct.unpack('>II', icon[16:24]), (44, 44))


if __name__ == '__main__':
    unittest.main()
