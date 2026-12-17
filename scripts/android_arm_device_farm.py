"""Prepare and exercise the qualified ARM64 APK on one AWS Device Farm device."""

import json
import os
import pathlib
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.request

from android_artifacts import inspect
from android_release_qa import PACKAGE, payload_members, sha

BUILD_TOOLS = pathlib.Path(os.environ['ANDROID_HOME']) / 'build-tools/36.0.0'


def write(path, data):
    path.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')


def run(*args, **kwargs):
    return subprocess.check_output(args, text=True, timeout=90, **kwargs)


def prepare(candidate, output):
    manifest = json.loads((candidate / 'release-manifest.json').read_text(encoding='utf-8'))
    if manifest['client'] != 'mobile-flutter' or manifest['platform'] != 'android':
        raise ValueError('Require a central Yasomi Android candidate')
    variants = [path for path in candidate.glob('*.apk') if inspect(path)['abis'] == ['arm64-v8a']]
    if len(variants) != 1:
        raise ValueError('Require exactly one ARM64-only APK')
    apk = variants[0]
    asset = next(item for item in manifest['assets'] if item['file'] == apk.name)
    inspected = inspect(apk)
    if any(asset[key] != inspected[key] for key in ('sha256', 'bytes', 'abis')):
        raise ValueError('Candidate manifest differs from Android package bytes')
    badging = run(BUILD_TOOLS / 'aapt', 'dump', 'badging', apk)
    if f"name='{PACKAGE}'" not in badging or 'application-debuggable' in badging:
        raise ValueError('Require the non-debuggable Yasomi release package')
    write(output / 'candidate.json', dict(inspected, file=apk.name, run_id=os.environ['PACKAGE_RUN']))
    return apk


def sign_for_smoke(apk, scratch, output):
    env = dict(os.environ, YASOMI_QA_STORE_PASSWORD=secrets.token_urlsafe(32))
    key = scratch / 'ephemeral-ci.p12'
    aligned = scratch / 'aligned.apk'
    signed = scratch / 'yasomi-arm64-test-signed.apk'
    run('keytool', '-genkeypair', '-keystore', key, '-storetype', 'PKCS12',
        '-storepass:env', 'YASOMI_QA_STORE_PASSWORD', '-alias', 'yasomi-ci', '-keyalg', 'RSA',
        '-keysize', '3072', '-validity', '1', '-dname', 'CN=Yasomi CI only', env=env)
    run(BUILD_TOOLS / 'zipalign', '-P', '16', '-f', '4', apk, aligned)
    run(BUILD_TOOLS / 'apksigner', 'sign', '--ks', key, '--ks-key-alias', 'yasomi-ci',
        '--ks-pass', 'env:YASOMI_QA_STORE_PASSWORD', '--out', signed, aligned, env=env)
    certificate = run(BUILD_TOOLS / 'apksigner', 'verify', '--print-certs', signed)
    if payload_members(apk) != payload_members(signed):
        raise ValueError('Ephemeral signing altered the release payload')
    write(output / 'test-signature.json', {'apk_sha256': sha(apk), 'test_copy_sha256': sha(signed),
                                           'payload_members_unchanged': True, 'certificate': certificate})
    return signed


def aws(action, *args):
    return json.loads(run('aws', 'devicefarm', action, *args, '--output', 'json', '--no-cli-pager'))


def wait(action, key, arn, finished, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        current = aws(action, '--arn', arn)[key]
        if current['status'] in finished:
            return current
        time.sleep(10)
    raise TimeoutError(f'Device Farm did not finish {action}')


def physical_arm(device):
    architecture = device.get('cpu', {}).get('architecture', '').lower()
    return (device.get('platform') == 'ANDROID' and device.get('deviceType') == 'PHYSICAL'
            and architecture.startswith(('arm', 'aarch64')))


def smoke(apk, output):
    project = os.environ['DEVICE_FARM_PROJECT']
    device_arn = os.environ['DEVICE_FARM_DEVICE']
    device = aws('get-device', '--arn', device_arn)['device']
    if not physical_arm(device):
        raise ValueError('Require a physical Android device with an ARM CPU')
    upload = aws('create-upload', '--project-arn', project, '--name', apk.name, '--type', 'ANDROID_APP')['upload']
    # Keep the presigned upload URL out of process error output and job logs.
    with apk.open('rb') as binary:
        put = urllib.request.Request(upload['url'], data=binary, method='PUT',
                                     headers={'Content-Length': str(apk.stat().st_size)})
        try:
            with urllib.request.urlopen(put, timeout=120):
                pass
        except OSError:
            raise RuntimeError('Device Farm APK upload failed') from None
    uploaded = wait('get-upload', 'upload', upload['arn'], {'SUCCEEDED', 'FAILED'}, 240)
    if uploaded['status'] != 'SUCCEEDED':
        raise RuntimeError('Device Farm rejected the ARM64 candidate APK')
    selection = {'filters': [{'attribute': 'ARN', 'operator': 'EQUALS', 'values': [device_arn]}], 'maxDevices': 1}
    test = {'type': 'BUILTIN_FUZZ', 'parameters': {'event_count': '90', 'throttle': '250', 'seed': '7'}}
    name = f"Yasomi ARM64 smoke {os.environ['GITHUB_RUN_ID']}-{os.environ['GITHUB_RUN_ATTEMPT']}"
    run_record = aws('schedule-run', '--project-arn', project, '--app-arn', upload['arn'], '--name', name,
                     '--device-selection-configuration', json.dumps(selection), '--test', json.dumps(test),
                     '--execution-configuration', 'jobTimeoutMinutes=5')
    arn = run_record['run']['arn']
    write(output / 'device-run.json', run_record)
    try:
        result = wait('get-run', 'run', arn, {'COMPLETED'}, 900)
    except TimeoutError:
        aws('stop-run', '--arn', arn)
        raise
    jobs = aws('list-jobs', '--arn', arn)['jobs']
    write(output / 'device-run.json', {'run': result, 'jobs': jobs})
    if (result['result'] != 'PASSED' or len(jobs) != 1 or jobs[0]['result'] != 'PASSED'
            or jobs[0]['device']['arn'] != device_arn or not physical_arm(jobs[0]['device'])):
        raise RuntimeError('ARM64 APK smoke did not pass on the selected physical device')


if __name__ == '__main__':
    candidate, output = map(pathlib.Path, sys.argv[1:3])
    output.mkdir(parents=True, exist_ok=True)
    apk = prepare(candidate, output)
    with tempfile.TemporaryDirectory(dir=os.environ['RUNNER_TEMP']) as scratch:
        signed = sign_for_smoke(apk, pathlib.Path(scratch), output)
        if sys.argv[3:] == ['--physical']:
            smoke(signed, output)
