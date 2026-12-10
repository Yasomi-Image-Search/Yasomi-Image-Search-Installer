"""Allow only the reviewed Serde triplet lock refresh, without dependency drift."""
import pathlib
import re
import sys
import tomllib


def retain_reviewed_triplet(before_text, generated_text):
    """Keep the old graph; take only the three resolved registry package blocks."""
    allowed = {'serde', 'serde_core', 'serde_derive'}
    before_packages = tomllib.loads(before_text)['package']
    generated_packages = tomllib.loads(generated_text)['package']
    old = {(p['name'], p['version'], p.get('source')): p for p in before_packages if p['name'] not in allowed}
    new = {(p['name'], p['version'], p.get('source')): p for p in generated_packages if p['name'] not in allowed}
    if old.keys() != new.keys():
        raise ValueError('Unreviewed resolver package delta')
    for key in old:
        if old[key] == new[key]:
            continue
        expected = dict(old[key])
        expected['dependencies'] = [dependency.replace('syn 3.0.10', 'syn 2.0.119') for dependency in expected.get('dependencies', [])]
        if key != ('bindgen', '0.73.2', 'registry+https://github.com/rust-lang/crates.io-index') or new[key] != expected:
            raise ValueError('Unreviewed resolver edge delta')
        print('Preserving reviewed baseline bindgen 0.73.2 edge to syn 3.0.10')
    generated = {}
    for block in re.findall(r'\[\[package\]\]\n.*?(?=\n\[\[package\]\]|\Z)', generated_text, re.S):
        package = tomllib.loads(block)['package'][0]
        if package['name'] in allowed:
            if package['name'] in generated:
                raise ValueError('Ambiguous Serde package')
            generated[package['name']] = block
    def replace(match):
        package = tomllib.loads(match.group())['package'][0]
        return generated[package['name']] if package['name'] in allowed else match.group()
    result = re.sub(r'\[\[package\]\]\n.*?(?=\n\[\[package\]\]|\Z)', replace, before_text, flags=re.S)
    guard(tomllib.loads(before_text), tomllib.loads(result))
    return result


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
    if sys.argv[1] == '--retain-triplet':
        before, generated = map(pathlib.Path, sys.argv[2:])
        generated.write_text(retain_reviewed_triplet(before.read_text(encoding='utf-8'), generated.read_text(encoding='utf-8')), encoding='utf-8')
    else:
        guard(*(tomllib.loads(pathlib.Path(path).read_text(encoding='utf-8')) for path in sys.argv[1:]))
