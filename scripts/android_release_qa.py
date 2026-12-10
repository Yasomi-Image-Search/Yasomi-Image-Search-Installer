"""Hosted OS lifecycle for ephemeral signed copies of exact release APKs."""
import hashlib
import json
import os
import pathlib
import re
import secrets
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile
from android_artifacts import inspect

PACKAGE = 'org.yasomi.yasomi_mobile'
PROVIDERS = ('Pinterest', 'Tumblr', 'Flickr', 'Pixiv', 'Safebooru', 'Danbooru', 'Gelbooru', 'Yande', 'Konachan', 'DeviantArt', 'ArtStation', 'GIPHY', 'KLIPY', 'Tenor', 'Imgur', 'Reddit', 'Lemmy', 'Wallhaven', 'Wallpaper', 'Unsplash', 'Pexels', 'Pixabay', '500px', 'Openverse', 'Wikimedia', 'Internet Archive', 'Metropolitan', 'Art Institute', 'Smithsonian', 'NASA')


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def payload_members(path):
    with zipfile.ZipFile(path) as archive:
        return {entry.filename: hashlib.sha256(archive.read(entry)).hexdigest() for entry in archive.infolist() if not entry.is_dir() and not (entry.filename.upper().startswith('META-INF/') and (entry.filename.upper().endswith(('.RSA', '.DSA', '.EC', '.SF')) or entry.filename.upper() == 'META-INF/MANIFEST.MF'))}


def select_variants(paths, abi):
    variants = [(path, inspect(path)['abis']) for path in paths]
    universal = [path for path, abis in variants if abi in abis and len(abis) > 1]
    split = [path for path, abis in variants if abis == [abi]]
    if len(universal) != 1 or len(split) != 1:
        raise ValueError('Require exactly one universal and one device-ABI release APK')
    return universal[0], split[0]


def bounds(node):
    values = list(map(int, re.findall(r'\d+', node.attrib.get('bounds', ''))))
    if len(values) != 4 or values[2] <= values[0] or values[3] <= values[1]:
        raise ValueError('UI node has no usable bounds')
    return values


def label(node):
    return node.attrib.get('text', '') + ' ' + node.attrib.get('content-desc', '')


def main():
    if os.environ.get('GITHUB_ACTIONS') != 'true':
        raise SystemExit('Hosted runner only')
    source, output = map(pathlib.Path, sys.argv[1:])
    output.mkdir(parents=True, exist_ok=True)
    serial = os.environ.get('YASOMI_ANDROID_SERIAL', 'emulator-5556')
    sdk = pathlib.Path(os.environ['ANDROID_HOME'])
    build = sorted((sdk / 'build-tools').glob('*/apksigner'))[-1].parent

    def run(arguments, **kwargs):
        return subprocess.run(list(map(str, arguments)), check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=90, **kwargs).stdout

    def adb(*arguments):
        return run([sdk / 'platform-tools/adb', '-s', serial, *arguments])

    def nodes(stage):
        adb('shell', 'uiautomator', 'dump', '/sdcard/yasomi-release-qa.xml')
        text = adb('shell', 'cat', '/sdcard/yasomi-release-qa.xml')
        (output / f'{stage}.xml').write_text(text, encoding='utf-8')
        all_nodes = list(ET.fromstring(text).iter('node'))
        # A known launcher ANR is infrastructure evidence, never an app-ANR waiver.
        if any(node.attrib.get('package') == 'android' and node.attrib.get('text') == "Pixel Launcher isn't responding" for node in all_nodes):
            (output / f'{stage}-launcher-anr.xml').write_text(text, encoding='utf-8')
            close = next(node for node in all_nodes if node.attrib.get('resource-id') == 'android:id/aerr_close')
            tap(close)
            adb('shell', 'am', 'start', '-W', '-n', PACKAGE + '/.MainActivity')
            return []
        return [node for node in all_nodes if node.attrib.get('package') == PACKAGE]

    def wait_nodes(stage, predicate):
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            try:
                current = nodes(stage)
                if predicate(current):
                    return current
            except (subprocess.SubprocessError, ET.ParseError, StopIteration, ValueError, RuntimeError):
                pass
            time.sleep(1)
        raise RuntimeError(f'Release UI did not satisfy {stage}')

    def screenshot(stage):
        with (output / f'{stage}.png').open('wb') as stream:
            subprocess.run([str(sdk / 'platform-tools/adb'), '-s', serial, 'exec-out', 'screencap', '-p'], stdout=stream, check=True, timeout=30)

    def tap(node):
        x1, y1, x2, y2 = bounds(node)
        adb('shell', 'input', 'tap', (x1 + x2) // 2, (y1 + y2) // 2)

    def settings(stage):
        current = wait_nodes(stage + '-navigation', lambda items: any('Settings' in label(node) for node in items))
        tap(next(node for node in current if 'Settings' in label(node)))
        return wait_nodes(stage + '-settings', lambda items: any('Performance mode' in label(node) for node in items))

    def performance(current):
        direct = [node for node in current if 'Performance mode' in label(node) and node.attrib.get('checkable') == 'true']
        if direct:
            return direct[0]
        title = next(node for node in current if 'Performance mode' in label(node))
        _, y1, _, y2 = bounds(title)
        switches = [node for node in current if node.attrib.get('checkable') == 'true']
        switches.sort(key=lambda node: abs(sum(bounds(node)[1::2]) / 2 - (y1 + y2) / 2))
        if not switches or abs(sum(bounds(switches[0])[1::2]) / 2 - (y1 + y2) / 2) > 160:
            raise RuntimeError('Performance preference switch unavailable')
        return switches[0]

    def launch(stage):
        adb('shell', 'am', 'start', '-W', '-n', PACKAGE + '/.MainActivity')
        current = wait_nodes(stage, lambda items: 'Hybrid Search' in ' '.join(map(label, items)) and any(provider in ' '.join(map(label, items)) for provider in PROVIDERS))
        # API35's windows-only subsection omits the display focus summary.
        focus = adb('shell', 'dumpsys', 'window')
        (output / f'{stage}-window.txt').write_text(focus, encoding='utf-8')
        if not any(PACKAGE + '/' in line and ('mCurrentFocus=' in line or 'mFocusedApp=' in line) for line in focus.splitlines()):
            raise RuntimeError('Native catalog exists without the release activity in foreground')
        if not adb('shell', 'pidof', PACKAGE).strip():
            raise RuntimeError('Release process exited after native catalog startup')
        screenshot(stage)
        return sorted({provider for provider in PROVIDERS if provider in ' '.join(map(label, current))})

    original_hashes = {path.name: sha(path) for path in source.glob('*.apk')}
    abi = adb('shell', 'getprop', 'ro.product.cpu.abi').strip()
    universal, split = select_variants(list(source.glob('*.apk')), abi)
    if adb('shell', 'pm', 'list', 'packages', PACKAGE).strip():
        raise RuntimeError('Preserve an unexpected pre-existing app identity')
    evidence = {'production_release': False, 'qualification': 'functional checkpoint only; curated dependency/package gates are separate', 'device_abi': abi, 'source_apk_sha256': original_hashes, 'variants': [], 'arm_runtime_tested': False, 'aab_runtime': 'not directly installable; archive/signature inspection is separate'}
    installed = False
    try:
        with tempfile.TemporaryDirectory(prefix='yasomi-release-sign-', dir=os.environ['RUNNER_TEMP']) as temporary:
            scratch = pathlib.Path(temporary)
            environment = dict(os.environ, YASOMI_QA_STORE_PASSWORD=secrets.token_urlsafe(32))
            key = scratch / 'ephemeral-ci-only.p12'
            run(['keytool', '-genkeypair', '-keystore', key, '-storetype', 'PKCS12', '-storepass:env', 'YASOMI_QA_STORE_PASSWORD', '-alias', 'yasomi-ci-only', '-keyalg', 'RSA', '-keysize', '3072', '-validity', '1', '-dname', 'CN=Yasomi CI release test only'], env=environment)
            copies = []
            for path in (universal, split):
                badging = run([build / 'aapt', 'dump', 'badging', path])
                if f"name='{PACKAGE}'" not in badging or 'application-debuggable' in badging:
                    raise ValueError('Require exact non-debuggable Yasomi release package')
                version = int(re.search(r"versionCode='(\d+)'", badging).group(1))
                aligned = scratch / ('aligned-' + path.name)
                signed = scratch / ('test-signed-' + path.name)
                run([build / 'zipalign', '-P', '16', '-f', '4', path, aligned])
                run([build / 'apksigner', 'sign', '--ks', key, '--ks-key-alias', 'yasomi-ci-only', '--ks-pass', 'env:YASOMI_QA_STORE_PASSWORD', '--out', signed, aligned], env=environment)
                certificate = run([build / 'apksigner', 'verify', '--verbose', '--print-certs', signed])
                if payload_members(path) != payload_members(signed):
                    raise ValueError('Signing must not change any original non-signature APK entry')
                entry = {'file': path.name, 'original_sha256': sha(path), 'test_copy_sha256': sha(signed), 'version_code': version, 'debuggable': False, 'payload_members_unchanged': True, 'test_certificate_sha256': re.findall(r'certificate SHA-256 digest:\s*([0-9a-fA-F]+)', certificate)}
                evidence['variants'].append(entry)
                copies.append(signed)
            if evidence['variants'][1]['version_code'] < evidence['variants'][0]['version_code']:
                raise ValueError('Host split would require an OS downgrade; do not bypass it')
            adb('logcat', '-c')
            adb('install', '--no-incremental', copies[0])
            installed = True
            evidence['variants'][0]['native_catalog_visible'] = launch('universal-installed')
            current = settings('before-upgrade')
            previous = performance(current).attrib.get('checked') == 'true'
            tap(performance(current))
            wait_nodes('preference-changed', lambda items: (performance(items).attrib.get('checked') == 'true') != previous)
            time.sleep(1)
            adb('shell', 'am', 'force-stop', PACKAGE)
            launch('universal-reloaded')
            if (performance(settings('preference-reloaded')).attrib.get('checked') == 'true') == previous:
                raise RuntimeError('Preference did not persist across release process restart')
            adb('shell', 'am', 'force-stop', PACKAGE)
            adb('install', '--no-incremental', '-r', copies[1])
            evidence['variants'][1]['native_catalog_visible'] = launch('host-split-upgraded')
            if (performance(settings('after-upgrade')).attrib.get('checked') == 'true') == previous:
                raise RuntimeError('Standard OS upgrade did not preserve the saved preference')
            screenshot('upgraded-preference-preserved')
            evidence['preference_preserved'] = True
            adb('uninstall', PACKAGE)
            installed = False
            if adb('shell', 'pm', 'list', 'packages', PACKAGE).strip():
                raise RuntimeError('Standard OS uninstall did not remove the identity')
            evidence['uninstall_passed'] = True
    finally:
        try:
            screenshot('final-state')
        except subprocess.SubprocessError as error:
            evidence['screenshot_error'] = str(error)
        if installed:
            try:
                adb('uninstall', PACKAGE)
            except subprocess.SubprocessError as error:
                evidence['cleanup_error'] = str(error)
        try:
            (output / 'logcat.txt').write_text(adb('logcat', '-d', '-v', 'threadtime', '-s', 'flutter', 'AndroidRuntime'), encoding='utf-8')
        except subprocess.SubprocessError as error:
            evidence['logcat_error'] = str(error)
        evidence['original_candidates_unchanged'] = original_hashes == {path.name: sha(path) for path in source.glob('*.apk')}
        (output / 'release-lifecycle.json').write_text(json.dumps(evidence, indent=2), encoding='utf-8')
        if not evidence['original_candidates_unchanged']:
            raise ValueError('Original unsigned/signed candidates were modified')
        if 'cleanup_error' in evidence:
            raise RuntimeError('Test app cleanup failed; see recorded cleanup_error')


if __name__ == '__main__':
    main()
