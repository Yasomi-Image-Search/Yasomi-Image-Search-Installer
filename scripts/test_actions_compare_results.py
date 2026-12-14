import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from dependency_policy import MINIMUMS


class ComparisonAttemptTests(unittest.TestCase):
    def test_failed_attempt_is_preserved_without_successful_measurements(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            for name in ('rust-source/Cargo.lock', 'flutter-source/rust/Cargo.lock'):
                lock = root / name
                lock.parent.mkdir(parents=True)
                minimums = ''.join(f'[[package]]\nname="{package}"\nversion="{".".join(map(str, version))}"\n' for package, version in MINIMUMS.items())
                lock.write_text(minimums + '[[package]]\nname="yasomi-engine"\nversion="0.1.0"\nsource="git+https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Engine#' + 'a' * 40 + '"\n', encoding='utf-8')
            environment = dict(os.environ, GITHUB_ACTIONS='true', GITHUB_RUN_ID='123', GITHUB_RUN_ATTEMPT='2', RUST_OUTCOME='failure', FLUTTER_OUTCOME='success', EXPECTED_ENGINE_COMMIT='a' * 40)
            script = pathlib.Path(__file__).with_name('actions_compare_results.py').resolve()
            for requested, success in [('a' * 40, True), ('b' * 40, False), ('', False)]:
                check = subprocess.run([sys.executable, str(script), '--check-engine'], cwd=root, env=dict(environment, EXPECTED_ENGINE_COMMIT=requested), capture_output=True)
                self.assertEqual(check.returncode == 0, success, check.stderr.decode())
            qualification = json.loads((root / 'comparison/engine-qualification.json').read_text(encoding='utf-8'))
            self.assertEqual(qualification['verified_engine_commit'], 'a' * 40)
            result = subprocess.run([sys.executable, str(script)], cwd=root, env=environment, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b'Both original workflow attempts must succeed', result.stderr)
            attempts = json.loads((root / 'comparison/attempts.json').read_text(encoding='utf-8'))
            self.assertEqual(attempts['actions_attempt'], '2')
            self.assertEqual(attempts['rust_outcome'], 'failure')
            self.assertEqual(attempts['automatic_retries'], 0)
            self.assertFalse((root / 'comparison/comparison.json').exists())


if __name__ == '__main__':
    unittest.main()
