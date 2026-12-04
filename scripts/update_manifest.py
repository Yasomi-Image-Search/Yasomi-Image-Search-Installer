"""Prepare update.json from actual packages; signing is a separate offline step."""
import argparse
import hashlib
import json
import pathlib
import re
from bundle import reject_secrets

REPOSITORY = 'Yasomi-Image-Search/Yasomi-Image-Search-Installer'
SEMVER = re.compile(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?')


def prepare(output: pathlib.Path, version: str, channel: str, notes: str, assets):
    match = SEMVER.fullmatch(version)
    if not match or channel not in ('stable', 'prerelease') or (channel == 'stable') != (match[4] is None):
        raise ValueError('Semantic version and update channel must agree')
    if match[4] and any(part.isdecimal() and len(part) > 1 and part.startswith('0') for part in match[4].split('.')):
        raise ValueError('Numeric prerelease identifiers must not have leading zeroes')
    if output.exists() or len(notes.encode('utf-8')) > 128 * 1024 or not 1 <= len(assets) <= 100:
        raise ValueError('Output must be new; notes and asset counts must be bounded')
    names = set()
    entries = []
    for edition, platform, architecture, name in assets:
        path = pathlib.Path(name)
        reject_secrets(path)
        if not path.is_file() or path.is_symlink() or path.is_junction() or not 0 < path.stat().st_size <= 2 * 1024**3:
            raise ValueError('Each update asset must be a regular package file of at most 2 GiB')
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._+-]{0,179}', path.name) or path.name.lower() in names:
            raise ValueError('Asset filenames must be safe and unique')
        if edition not in ('rust', 'flutter', 'mobile', 'installer') or platform not in ('windows', 'linux', 'android', 'macos'):
            raise ValueError('Unsupported edition or platform')
        if (edition == 'mobile') != (platform == 'android') or architecture not in ('x86_64', 'aarch64', 'arm64-v8a', 'armeabi-v7a', 'universal') or architecture in ('arm64-v8a', 'armeabi-v7a', 'universal') and platform != 'android':
            raise ValueError('Incompatible edition, platform or architecture')
        names.add(path.name.lower())
        with path.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        entries.append(dict(file=path.name, edition=edition, platform=platform, architecture=architecture,
                            url=f'https://github.com/{REPOSITORY}/releases/download/v{version}/{path.name}',
                            sha256=digest, bytes=path.stat().st_size, signing='unverified'))
    release = dict(schema=1, version=version, engine_protocol=1, channel=channel, release_notes=notes, assets=entries)
    encoded = json.dumps(release, indent=2, ensure_ascii=False).encode('utf-8')
    if len(encoded) > 1024 * 1024:
        raise ValueError('Update metadata exceeds the transport limit')
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('xb') as stream:
        stream.write(encoded)
    return release


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=pathlib.Path)
    parser.add_argument('--version', required=True)
    parser.add_argument('--channel', choices=['stable', 'prerelease'], default='stable')
    parser.add_argument('--notes', type=pathlib.Path, required=True)
    parser.add_argument('--asset', nargs=4, action='append', required=True, metavar=('EDITION', 'PLATFORM', 'ARCH', 'PACKAGE'))
    args = parser.parse_args()
    prepare(args.output, args.version, args.channel, args.notes.read_text(encoding='utf-8'), args.asset)
    print('Prepared unsigned update metadata. Sign these exact bytes offline; publish update.json and raw update.sig only after release gates pass.')
