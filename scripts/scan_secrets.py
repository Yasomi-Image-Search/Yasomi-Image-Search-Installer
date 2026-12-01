"""Fail on recognizable private keys and provider credentials in tracked source.

This supplements GitHub secret scanning; it is not a complete credential detector.
"""
import pathlib
import re
import subprocess

PATTERNS = [
    re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
    re.compile(rb'\bgh[opusr]_[A-Za-z0-9]{36,255}\b'),
    re.compile(rb'\bgithub_pat_[A-Za-z0-9_]{40,255}\b'),
    re.compile(rb'\bAKIA[0-9A-Z]{16}\b'),
]


def findings(data: bytes):
    return any(pattern.search(data) for pattern in PATTERNS)


if __name__ == '__main__':
    paths = subprocess.check_output(['git', 'ls-files', '-z']).decode('utf-8').split('\0')
    failures = []
    for name in filter(None, paths):
        path = pathlib.Path(name)
        if not path.is_file():
            continue
        if path.name == '.env' or path.suffix in ('.p12', '.pfx', '.jks', '.keystore'):
            failures.append(name)
        elif path.stat().st_size <= 16 * 1024**2 and findings(path.read_bytes()):
            failures.append(name)
    if failures:
        raise SystemExit('Recognizable secret material in tracked files: ' + ', '.join(failures))
    print('No recognized private-key or credential signatures found in tracked files')
