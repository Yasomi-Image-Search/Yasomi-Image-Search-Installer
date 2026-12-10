import copy
import unittest
from guard_serde_lock import guard


class LockGuardTests(unittest.TestCase):
    def test_only_reviewed_triplet_can_change(self):
        before = {'package': [{'name': name, 'version': '1.0.229'} for name in ('serde', 'serde_core', 'serde_derive')] + [{'name': 'other', 'version': '1.0.0'}]}
        after = copy.deepcopy(before)
        for package in after['package'][:3]:
            package['version'] = '1.0.230'
        guard(before, after)
        after['package'][-1]['version'] = '2.0.0'
        with self.assertRaisesRegex(ValueError, 'Unrelated'):
            guard(before, after)
