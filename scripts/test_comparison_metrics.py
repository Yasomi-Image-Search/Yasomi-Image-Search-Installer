import copy
import unittest
from comparison_metrics import COMMON, WORKLOAD, validate


class CommonMeasurementTests(unittest.TestCase):
    def test_requires_defined_schema2_points_and_ignores_legacy_alias(self):
        report = {'metric_schema_version': 2, 'workload_id': WORKLOAD,
                  'metric_definitions': {'total_workload_ms': 'process launch to successful exit'},
                  'application': {'schema_version': 2, 'search_first_response_ms': 10,
                                  'search_first_thumbnail_bytes_ms': 20,
                                  'search_first_thumbnail_ms': 900,
                                  'metric_definitions': {field: 'explicit boundary' for field in COMMON}}}
        self.assertEqual(validate(report), dict(zip(COMMON, (10, 20))))
        for field in COMMON:
            for value in (None, True, -1, float('nan'), float('inf')):
                invalid = copy.deepcopy(report)
                invalid['application'][field] = value
                with self.assertRaises(ValueError):
                    validate(invalid)
        legacy = copy.deepcopy(report)
        del legacy['application']['search_first_thumbnail_bytes_ms']
        with self.assertRaises(ValueError):
            validate(legacy)
        for key, value in (('metric_schema_version', 1), ('workload_id', 'search-only')):
            invalid = copy.deepcopy(report)
            invalid[key] = value
            with self.assertRaises(ValueError):
                validate(invalid)
