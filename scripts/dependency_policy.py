"""Reviewed minimum versions shared by package and comparison source gates."""
import re

MINIMUMS = {'serde_json': (1, 0, 157), 'pin-project-lite': (0, 2, 19),
            'serde': (1, 0, 230), 'serde_core': (1, 0, 230), 'serde_derive': (1, 0, 230)}


def validate(packages):
    if MINIMUMS.keys() - {package['name'] for package in packages}:
        raise ValueError('Client lock is missing a required reviewed dependency')
    for package in packages:
        if package['name'] not in MINIMUMS:
            continue
        version = package['version']
        if not re.fullmatch(r'\d+\.\d+\.\d+', version) or tuple(map(int, version.split('.'))) < MINIMUMS[package['name']]:
            raise ValueError(f"Client lock needs the reviewed dependency minimum for {package['name']}")
