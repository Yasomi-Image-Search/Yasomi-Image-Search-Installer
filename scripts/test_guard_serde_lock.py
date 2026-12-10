import copy
import unittest
from guard_serde_lock import guard, retain_reviewed_triplet


class LockGuardTests(unittest.TestCase):
    def test_discards_unrelated_resolver_edge_changes_without_weakening_guard(self):
        before = '\n'.join(f'[[package]]\nname = "{name}"\nversion = "1.0.229"\n' for name in ('serde', 'serde_core', 'serde_derive')) + '\n[[package]]\nname = "bindgen"\nversion = "0.73.2"\nsource = "registry+https://github.com/rust-lang/crates.io-index"\ndependencies = ["syn 3.0.10"]\n'
        generated = before.replace('1.0.229', '1.0.230').replace('syn 3.0.10', 'syn 2.0.119')
        self.assertEqual(retain_reviewed_triplet(before, generated), before.replace('1.0.229', '1.0.230'))
        with self.assertRaisesRegex(ValueError, 'Unreviewed'):
            retain_reviewed_triplet(before, generated.replace('syn 2.0.119', 'syn 2.0.120'))

    def test_only_reviewed_triplet_can_change(self):
        before = {'package': [{'name': name, 'version': '1.0.229'} for name in ('serde', 'serde_core', 'serde_derive')] + [{'name': 'other', 'version': '1.0.0'}]}
        after = copy.deepcopy(before)
        for package in after['package'][:3]:
            package['version'] = '1.0.230'
        guard(before, after)
        after['package'][-1]['version'] = '2.0.0'
        with self.assertRaisesRegex(ValueError, 'Unrelated'):
            guard(before, after)
