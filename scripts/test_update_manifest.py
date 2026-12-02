import hashlib
import pathlib
import tempfile
import unittest
from update_manifest import prepare


class UpdateMetadataTests(unittest.TestCase):
    def test_hashes_actual_bytes_and_uses_only_central_release_urls(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            asset = root / 'yasomi-rust.zip'
            asset.write_bytes(b'actual candidate package')
            release = prepare(root / 'update.json', '0.2.0', 'stable', 'Release notes', [('rust', 'windows', 'x86_64', asset)])
            self.assertEqual(release['assets'][0]['sha256'], hashlib.sha256(asset.read_bytes()).hexdigest())
            self.assertEqual(release['assets'][0]['url'], 'https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/releases/download/v0.2.0/yasomi-rust.zip')
            self.assertEqual(release['assets'][0]['signing'], 'unverified')
            with self.assertRaises(ValueError):
                prepare(root / 'update.json', '0.2.0', 'stable', '', [('rust', 'windows', 'x86_64', asset)])

    def test_rejects_bad_channels_and_cross_platform_assets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            asset = root / 'candidate.zip'
            asset.write_bytes(b'package')
            for version, channel, edition, platform, architecture in [
                ('0.2.0-beta.1', 'stable', 'rust', 'windows', 'x86_64'),
                ('0.2.0', 'prerelease', 'rust', 'windows', 'x86_64'),
                ('0.2.0-01', 'prerelease', 'rust', 'windows', 'x86_64'),
                ('0.2.0', 'stable', 'mobile', 'windows', 'x86_64'),
                ('0.2.0', 'stable', 'rust', 'linux', 'universal'),
            ]:
                with self.assertRaises(ValueError):
                    prepare(root / 'out.json', version, channel, '', [(edition, platform, architecture, asset)])
            self.assertFalse((root / 'out.json').exists())


if __name__ == '__main__':
    unittest.main()
