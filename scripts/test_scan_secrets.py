import unittest
from scan_secrets import findings


class SecretScanTests(unittest.TestCase):
    def test_detects_keys_and_tokens_without_reporting_values(self):
        self.assertTrue(findings(b'-----BEGIN ' + b'PRIVATE KEY-----'))
        self.assertTrue(findings(b'gh' + b'o_' + b'x' * 36))
        self.assertFalse(findings(b'YASOMI_RELEASE_PUBLIC_KEY=<public hex key>'))
        self.assertFalse(findings(b'gho_REDACTED_EXAMPLE'))


if __name__ == '__main__':
    unittest.main()
