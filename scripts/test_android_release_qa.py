import pathlib
import tempfile
import unittest
import zipfile
from android_release_qa import payload_members, select_variants


def fixture(path, abis):
    machines = {'arm64-v8a': (2, 183), 'armeabi-v7a': (1, 40), 'x86_64': (2, 62)}
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('AndroidManifest.xml', b'release fixture')
        for abi in abis:
            size, machine = machines[abi]
            header = bytearray(20)
            header[:6] = b'\x7fELF' + bytes([size, 1])
            header[18:20] = machine.to_bytes(2, 'little')
            for library in ('libapp.so', 'libflutter.so', 'libyasomi_native.so'):
                archive.writestr(f'lib/{abi}/{library}', header)


class ReleaseGateTests(unittest.TestCase):
    def test_selects_only_universal_and_actual_device_split(self):
        with tempfile.TemporaryDirectory() as name:
            root = pathlib.Path(name)
            universal, host, arm = [root / path for path in ('universal.apk', 'host.apk', 'arm.apk')]
            fixture(universal, ['arm64-v8a', 'armeabi-v7a', 'x86_64'])
            fixture(host, ['x86_64'])
            fixture(arm, ['arm64-v8a'])
            self.assertEqual(select_variants([universal, arm, host], 'x86_64'), (universal, host))
            with self.assertRaises(ValueError):
                select_variants([universal, arm], 'x86_64')

    def test_signing_metadata_is_excluded_but_dex_changes_are_detected(self):
        with tempfile.TemporaryDirectory() as name:
            source, signed, changed = [pathlib.Path(name) / path for path in ('source.apk', 'signed.apk', 'changed.apk')]
            for path, body in ((source, b'original'), (signed, b'original'), (changed, b'altered')):
                with zipfile.ZipFile(path, 'w') as archive:
                    archive.writestr('classes.dex', body)
                    if path != source:
                        archive.writestr('META-INF/CI.RSA', b'public signature fixture')
            self.assertEqual(payload_members(source), payload_members(signed))
            self.assertNotEqual(payload_members(source), payload_members(changed))
