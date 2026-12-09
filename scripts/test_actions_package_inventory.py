import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest


class HostedInventoryTests(unittest.TestCase):
    def test_tools_are_excluded_and_debug_source_are_distinguished(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / 'tools').mkdir()
            for path in [root / 'yasomi-rust.deb', root / 'yasomi-rust-debug.pkg.tar.zst', root / 'corresponding-client-source.zip', root / 'tools/appimagetool-x86_64.AppImage', root / 'yasomi-mobile-0.1.0-android-notices.zip']:
                path.write_bytes(b'file-inventory fixture')
            environment = dict(os.environ, GITHUB_ACTIONS='true', GITHUB_SERVER_URL='https://github.com', GITHUB_REPOSITORY='Yasomi-Image-Search/Yasomi-Image-Search-Installer', GITHUB_RUN_ID='1')
            subprocess.run([sys.executable, str(pathlib.Path(__file__).with_name('actions_package_inventory.py')), str(root)], env=environment, check=True)
            result = json.loads((root / 'actions-assets.json').read_text())
            self.assertFalse(result['production_release'])
            assets = {entry['file']: entry for entry in result['assets']}
            self.assertEqual(len(assets), 4)
            self.assertTrue(assets['yasomi-rust-debug.pkg.tar.zst']['test_only'])
            self.assertEqual(assets['corresponding-client-source.zip']['kind'], 'source')
            self.assertEqual(assets['yasomi-mobile-0.1.0-android-notices.zip']['kind'], 'compliance')
            self.assertEqual(json.loads((root / 'candidate-files.spdx.json').read_text())['spdxVersion'], 'SPDX-2.3')


if __name__ == '__main__':
    unittest.main()
