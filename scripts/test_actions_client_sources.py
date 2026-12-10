import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
import zipfile


class SourceQualificationTests(unittest.TestCase):
    def test_exact_source_lock_must_meet_reviewed_security_minimums(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            for attempt, (json_version, pin_version, serde_version, success) in enumerate([
                ('1.0.154', '0.2.19', '1.0.230', False),
                ('1.0.157', '0.2.18', '1.0.230', False),
                ('1.0.157', '0.2.19', '1.0.229', False),
                ('1.0.157', '0.2.19', '1.0.230', True),
            ]):
                collected = root / str(attempt)
                (collected / 'bundle').mkdir(parents=True)
                with zipfile.ZipFile(collected / 'corresponding-client-source.zip', 'w') as archive:
                    archive.writestr('client-sha/Cargo.toml', '[package]\nname="fixture"\nversion="0.1.0"\n')
                    archive.writestr('client-sha/LICENSE', 'License fixture')
                    archive.writestr('client-sha/assets/fonts/OFL.txt', 'Font license fixture')
                    archive.writestr('client-sha/assets/fonts/README.md', 'Font provenance fixture')
                    serde = ''.join(f'[[package]]\nname="{name}"\nversion="{serde_version}"\n' for name in ('serde', 'serde_core', 'serde_derive'))
                    archive.writestr('client-sha/Cargo.lock', serde + f'[[package]]\nname="serde_json"\nversion="{json_version}"\n[[package]]\nname="pin-project-lite"\nversion="{pin_version}"\n')
                environment = dict(os.environ, GITHUB_ACTIONS='true', GITHUB_ENV=str(root / 'environment'))
                result = subprocess.run([sys.executable, str(pathlib.Path(__file__).with_name('actions_client_sources.py')), 'rust', str(collected)], env=environment, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self.assertEqual(result.returncode == 0, success, result.stderr.decode())
                self.assertEqual((collected / 'bundle/CLIENT-LICENSE').exists(), success)
                self.assertEqual((collected / 'bundle/CLIENT-FONT-OFL.txt').exists(), success)
                if success:
                    self.assertEqual((collected / 'bundle/CLIENT-FONT-OFL.txt').read_text(), 'Font license fixture')
                    self.assertEqual((collected / 'bundle/CLIENT-FONT-PROVENANCE.md').read_text(), 'Font provenance fixture')


if __name__ == '__main__':
    unittest.main()
