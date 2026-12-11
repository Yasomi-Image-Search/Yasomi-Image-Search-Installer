"""Validate explicitly defined common timing points, retaining legacy fields raw."""
import math

WORKLOAD = 'yasomi-openverse-moon-full-v1'
COMMON = ('search_first_response_ms', 'search_first_thumbnail_bytes_ms')


def validate(report):
    application = report['application']
    if report.get('metric_schema_version') != 2 or report.get('workload_id') != WORKLOAD or application.get('schema_version') != 2:
        raise ValueError('Require schema2 measurements for the exact common workload')
    if not isinstance(report.get('metric_definitions'), dict) or not report['metric_definitions']:
        raise ValueError('Require wrapper clock and sampling definitions')
    definitions = application.get('metric_definitions', {})
    for field in COMMON:
        value = application.get(field)
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            raise ValueError(f'Missing or invalid common measurement: {field}')
        if not isinstance(definitions.get(field), str) or not definitions[field].strip():
            raise ValueError(f'Missing application measurement definition: {field}')
    return {field: application[field] for field in COMMON}
