"""Validate hosted raw release measurements; never fabricate a speed ranking."""
import json
import hashlib
import os
import pathlib
import sys
import tomllib
from dependency_policy import require_engine, validate
from comparison_metrics import WORKLOAD, validate as validate_metrics

if os.environ.get('GITHUB_ACTIONS') != 'true':
    raise SystemExit('Release comparison runs only on GitHub Actions')


def engine(lock):
    data = tomllib.loads(pathlib.Path(lock).read_text(encoding='utf-8'))
    validate(data['package'])
    return require_engine(data['package'], os.environ.get('EXPECTED_ENGINE_COMMIT'))


native_engine = engine('rust-source/Cargo.lock')
flutter_engine = engine('flutter-source/rust/Cargo.lock')
if native_engine != flutter_engine:
    raise ValueError('Compare clients with the same pinned engine revision')
root = pathlib.Path('comparison')
root.mkdir(exist_ok=True)
(root / 'engine-qualification.json').write_text(json.dumps({
    'expected_engine_commit': os.environ['EXPECTED_ENGINE_COMMIT'], 'verified_engine_commit': native_engine,
    'lock_sha256': {name: hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest() for name, path in
                    [('rust', 'rust-source/Cargo.lock'), ('flutter', 'flutter-source/rust/Cargo.lock')]},
}, indent=2), encoding='utf-8')
if '--check-engine' in sys.argv:
    print(f'Both release inputs pin engine {native_engine}')
    raise SystemExit(0)
attempts = {
    'actions_run': os.environ['GITHUB_RUN_ID'],
    'actions_attempt': os.environ['GITHUB_RUN_ATTEMPT'],
    'rust_outcome': os.environ['RUST_OUTCOME'],
    'flutter_outcome': os.environ['FLUTTER_OUTCOME'],
    'automatic_retries': 0,
}
(root / 'attempts.json').write_text(json.dumps(attempts, indent=2), encoding='utf-8')
if any(attempts[f'{edition}_outcome'] != 'success' for edition in ('rust', 'flutter')):
    raise ValueError('Both original workflow attempts must succeed; failed attempts remain recorded')
native = json.loads((root / 'rust.json').read_text(encoding='utf-8-sig'))
flutter = json.loads((root / 'flutter.json').read_text(encoding='utf-8-sig'))
native_origin = json.loads(pathlib.Path('rust-input/origin.json').read_text(encoding='utf-8'))
flutter_origin = json.loads(pathlib.Path('flutter-input/origin.json').read_text(encoding='utf-8'))
if native['source_commit'].strip() != native_origin['commit'] or flutter['source'].strip() != flutter_origin['commit']:
    raise ValueError('Measurement wrapper source does not match the collected artifact')
if native['application']['results'] != 20 or flutter['application']['results'] != 20:
    raise ValueError('Both full workflows must receive the required 20 search results')
for field in ('success', 'controller_workflow', 'favorite_persisted', 'collection_restored', 'cover_restored', 'history_persisted', 'private_history_excluded_from_backup'):
    if flutter['application'].get(field) is not True:
        raise ValueError(f'Flutter full workflow did not satisfy {field}')
if 'Openverse moon' not in native['workload'] or 'Openverse moon' not in flutter['application']['workload']:
    raise ValueError('Release measurements do not identify the common query workload')
common = {name: validate_metrics(report) for name, report in [('rust', native), ('flutter', flutter)]}
result = {
    'schema': 2, 'engine_commit': native_engine, 'workload_id': WORKLOAD,
    'workload': 'Openverse moon, safe search, first page 20, thumbnail/viewer/favorite/collection/permitted download/backup restore/history',
    'rust_source': native_origin, 'flutter_source': flutter_origin,
    'common_measurement_points': common,
    'measurements': {name: {key: value.get(key) for key in ('renderer', 'metric_schema_version', 'workload_id', 'metric_definitions', 'os_window_handle_ready_ms', 'total_workload_ms', 'sampled_peak_working_set_bytes', 'sampled_cpu_ms', 'application', 'caveats')} for name, value in [('rust', native), ('flutter', flutter)]},
    'caveats': [
        'One sequential run of each release on the same hosted Windows VM, not a statistical benchmark.',
        'Both processes use their production controllers and isolated QA storage; each process must finish its full workflow.',
        'Public API/image/network latency can vary between runs.',
        'Rust uses winit software; Flutter uses its default Windows renderer. Renderer configurations are stated, not equated.',
        'Explicit screenshot/UI settle waits are included. Total workflow time is not pure computation or first-paint time.',
        'Flutter includes three 350 ms screenshot settle waits; its elapsed total is not adjusted to imply equivalent capture overhead.',
        'OS window-handle readiness may be unavailable for hidden Flutter startup. It is not a first-visible-frame measurement.',
        'Common response-ready and encoded-thumbnail-byte arrival fields use schema2 definitions. Legacy thumbnail fields are retained raw and are never compared as common points.',
        'Native event-loop startup begins at app::run entry and excludes the OS loader. Outer window readiness begins at process launch. Neither is first paint.',
        'Working set is observed approximately every 20 ms; exact CPU/clock boundaries are retained in each wrapper definition. GPU memory and energy consumption are not measured.',
        'No overall speed ranking is inferred from this single run.',
    ],
}
(root / 'comparison.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
