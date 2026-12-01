import unittest
from collect import validate_run

class CollectionTests(unittest.TestCase):
    def test_exact_successful_trusted_revision_required(self):
        commit = 'a' * 40
        metadata = dict(status='completed', conclusion='success', head_sha=commit, event='push')
        validate_run(metadata, commit)
        for field, value in [('status', 'in_progress'), ('conclusion', 'failure'),
                             ('head_sha', 'b' * 40), ('event', 'pull_request')]:
            with self.assertRaises(ValueError):
                validate_run(dict(metadata, **{field: value}), commit)
        with self.assertRaises(ValueError):
            validate_run(metadata, 'main')

if __name__ == '__main__':
    unittest.main()
