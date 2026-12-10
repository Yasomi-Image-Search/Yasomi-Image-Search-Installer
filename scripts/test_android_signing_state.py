import pathlib
import tempfile
import unittest
import zipfile
from android_signing_state import apk_state


class SigningStateTests(unittest.TestCase):
    def test_unsigned_and_invalid_jar_signature_are_distinct(self):
        with tempfile.TemporaryDirectory() as name:
            path = pathlib.Path(name) / 'fixture.apk'
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr('AndroidManifest.xml', b'fixture')
            self.assertEqual(apk_state(path, False, ''), 'unsigned')
            with zipfile.ZipFile(path, 'a') as archive:
                archive.writestr('META-INF/BAD.RSA', b'not a signature')
            self.assertEqual(apk_state(path, False, ''), 'invalid-signature')
            self.assertEqual(apk_state(path, True, 'Signer certificate DN: CN=Android Debug,O=Android'), 'debug-signed')
            self.assertEqual(apk_state(path, True, 'Signer certificate DN: CN=Owner'), 'signed')
