"""Reviewed minimum versions shared by package and comparison source gates."""
import re

MINIMUMS = {'serde_json': (1, 0, 157), 'pin-project-lite': (0, 2, 19),
            'serde': (1, 0, 230), 'serde_core': (1, 0, 230), 'serde_derive': (1, 0, 230)}


def require_engine(packages, expected):
    if not isinstance(expected, str) or not re.fullmatch(r'[0-9a-f]{40}', expected):
        raise ValueError('Require an explicit full lowercase engine commit')
    engines = [package for package in packages if package['name'] == 'yasomi-engine']
    if len(engines) != 1:
        raise ValueError('Require exactly one source-bound engine lock record')
    source = engines[0].get('source', '')
    match = re.fullmatch(r'git\+https://github\.com/Yasomi-Image-Search/Yasomi-Image-Search-Engine(?:\.git)?(?:\?[^#]*)?#([0-9a-f]{40})', source)
    if not match or match[1] != expected:
        raise ValueError('Client lock does not pin the explicitly requested Yasomi engine commit')
    return expected


def validate(packages):
    if MINIMUMS.keys() - {package['name'] for package in packages}:
        raise ValueError('Client lock is missing a required reviewed dependency')
    for package in packages:
        if package['name'] not in MINIMUMS:
            continue
        version = package['version']
        if not re.fullmatch(r'\d+\.\d+\.\d+', version) or tuple(map(int, version.split('.'))) < MINIMUMS[package['name']]:
            raise ValueError(f"Client lock needs the reviewed dependency minimum for {package['name']}")
