"""Allow only the reviewed Serde triplet lock refresh, without dependency drift."""
import pathlib
import sys
import tomllib


def guard(before, after):
    allowed = {'serde', 'serde_core', 'serde_derive'}
    previous = {p['name']: p for p in before['package'] if p['name'] in allowed}
    current = {p['name']: p for p in after['package'] if p['name'] in allowed}
    if sum(p['name'] in allowed for p in before['package']) != 3 or sum(p['name'] in allowed for p in after['package']) != 3 or previous.keys() != allowed or current.keys() != allowed or any(p['version'] != '1.0.230' for p in current.values()):
        raise ValueError('Require exactly the reviewed Serde triplet at 1.0.230')
    if [p for p in before['package'] if p['name'] not in allowed] != [p for p in after['package'] if p['name'] not in allowed]:
        old = {(p['name'], p['version'], p.get('source')): p for p in before['package'] if p['name'] not in allowed}
        new = {(p['name'], p['version'], p.get('source')): p for p in after['package'] if p['name'] not in allowed}
        for key in old.keys() | new.keys():
            if old.get(key) != new.get(key):
                print('Unrelated delta:', key, 'BEFORE', old.get(key), 'AFTER', new.get(key))
        raise ValueError('Unrelated lock entries changed during the narrow refresh')


if __name__ == '__main__':
    guard(*(tomllib.loads(pathlib.Path(path).read_text(encoding='utf-8')) for path in sys.argv[1:]))
