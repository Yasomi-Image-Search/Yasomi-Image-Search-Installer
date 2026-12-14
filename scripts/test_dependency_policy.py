import unittest
from dependency_policy import require_engine


class ExplicitEngineTests(unittest.TestCase):
    def test_exact_repository_and_unambiguous_full_pin_are_required(self):
        commit = 'a' * 40
        record = {'name': 'yasomi-engine', 'source': 'git+https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Engine?rev=' + commit + '#' + commit}
        self.assertEqual(require_engine([record], commit), commit)
        for expected in (None, '', 'a' * 7, 'A' * 40, 'b' * 40):
            with self.assertRaises(ValueError):
                require_engine([record], expected)
        for records in ([], [record, record], [dict(record, source=record['source'].replace('Yasomi-Image-Search-Engine', 'unrelated'))], [dict(record, source='registry+https://github.com/rust-lang/crates.io-index')], [dict(record, source=record['source'][:-1])]):
            with self.assertRaises(ValueError):
                require_engine(records, commit)
