"""Build a standard per-user MSIX from an actual native Windows client bundle.

MakeAppx is supplied by the installed Windows SDK. Signing is a separate step;
unsigned MSIX files cannot be presented as installable trusted releases.
"""
import argparse
import hashlib
import json
import pathlib
import re
import shutil
import struct
import subprocess
import xml.etree.ElementTree as ET
import zlib
from bundle import reject_secrets

EDITIONS = {'rust': 'yasomi-desktop.exe', 'flutter': 'yasomi_desktop.exe', 'installer': 'yasomi-setup.exe'}
ARCHITECTURES = {'x86_64': (0x8664, 'x64'), 'aarch64': (0xAA64, 'arm64')}
FOUNDATION = 'http://schemas.microsoft.com/appx/manifest/foundation/windows10'
UAP = 'http://schemas.microsoft.com/appx/manifest/uap/windows10'
RESCAP = 'http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities'


def png_icon(size: int):
    # Original Yasomi Y mark, rasterized from the same purple/black vector geometry.
    polygon = [(58, 62), (96, 62), (128, 115), (160, 62), (198, 62), (146, 150), (146, 194), (110, 194), (110, 150)]
    def inside(x, y):
        result = False
        previous = polygon[-1]
        for current in polygon:
            if (current[1] > y) != (previous[1] > y) and x < (previous[0] - current[0]) * (y - current[1]) / (previous[1] - current[1]) + current[0]:
                result = not result
            previous = current
        return result
    rows = bytearray()
    for y in range(size):
        rows.append(0)
        for x in range(size):
            rows.extend((139, 92, 246, 255) if inside((x + .5) * 256 / size, (y + .5) * 256 / size) else (8, 8, 8, 255))
    def chunk(name, data):
        return struct.pack('>I', len(data)) + name + data + struct.pack('>I', zlib.crc32(name + data))
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', size, size, 8, 6, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(bytes(rows))) + chunk(b'IEND', b'')


def validate_executable(path: pathlib.Path, architecture: str):
    with path.open('rb') as stream:
        header = stream.read(64)
        if len(header) < 64 or header[:2] != b'MZ':
            raise ValueError('Native Windows PE executable required')
        offset = int.from_bytes(header[60:64], 'little')
        if not 64 <= offset <= 1024 * 1024:
            raise ValueError('Invalid PE header offset')
        stream.seek(offset)
        pe = stream.read(6)
    if pe[:4] != b'PE\0\0' or int.from_bytes(pe[4:6], 'little') != ARCHITECTURES[architecture][0]:
        raise ValueError('Executable architecture does not match MSIX architecture')


def prepare(bundle: pathlib.Path, output: pathlib.Path, edition: str, version: str, architecture: str, publisher: str):
    if edition not in EDITIONS or architecture not in ARCHITECTURES or not re.fullmatch(r'\d+\.\d+\.\d+(?:\.\d+)?', version):
        raise ValueError('A numeric MSIX version and supported edition/architecture are required')
    components = [int(c) for c in version.split('.')]
    if any(c > 65535 for c in components) or components[0] == 0 and not any(components):
        raise ValueError('MSIX version components must be in range and nonzero overall')
    identity_version = '.'.join(map(str, components + [0] * (4 - len(components))))
    if not publisher.startswith('CN=') or len(publisher) > 1024 or any(c in publisher for c in '\n\r\0'):
        raise ValueError('Publisher must be the signing certificate subject, beginning with CN=')
    if not bundle.is_dir() or output.exists() or bundle.resolve() in output.resolve().parents:
        raise ValueError('Bundle must exist and output must be a new separate directory')
    files = sorted(bundle.rglob('*'))
    for path in [bundle, *files]:
        if path.is_symlink() or path.is_junction() or not path.resolve().is_relative_to(bundle.resolve()):
            raise ValueError('MSIX input must not contain links or junctions')
        reject_secrets(path.relative_to(bundle))
    validate_executable(bundle / EDITIONS[edition], architecture)
    output.mkdir(parents=True)
    stage = output / 'package'
    shutil.copytree(bundle, stage)
    assets = stage / 'YasomiPackageAssets'
    if assets.exists() or (stage / 'AppxManifest.xml').exists():
        raise ValueError('Input conflicts with generated MSIX package metadata')
    assets.mkdir()
    for name, size in [('StoreLogo.png', 50), ('Square44x44Logo.png', 44), ('Square150x150Logo.png', 150)]:
        (assets / name).write_bytes(png_icon(size))
    ET.register_namespace('', FOUNDATION)
    ET.register_namespace('uap', UAP)
    ET.register_namespace('rescap', RESCAP)
    package = ET.Element(f'{{{FOUNDATION}}}Package', {'IgnorableNamespaces': 'uap rescap'})
    ET.SubElement(package, f'{{{FOUNDATION}}}Identity', {'Name': f'Yasomi.ImageSearch.{edition.capitalize()}', 'Publisher': publisher, 'Version': identity_version, 'ProcessorArchitecture': ARCHITECTURES[architecture][1]})
    props = ET.SubElement(package, f'{{{FOUNDATION}}}Properties')
    for name, text in [('DisplayName', f'Yasomi {edition.capitalize()}'), ('PublisherDisplayName', 'Yasomi Image Search'), ('Logo', 'YasomiPackageAssets/StoreLogo.png')]:
        ET.SubElement(props, f'{{{FOUNDATION}}}{name}').text = text
    deps = ET.SubElement(package, f'{{{FOUNDATION}}}Dependencies')
    ET.SubElement(deps, f'{{{FOUNDATION}}}TargetDeviceFamily', {'Name': 'Windows.Desktop', 'MinVersion': '10.0.17763.0', 'MaxVersionTested': '10.0.26100.0'})
    resources = ET.SubElement(package, f'{{{FOUNDATION}}}Resources')
    ET.SubElement(resources, f'{{{FOUNDATION}}}Resource', {'Language': 'en-us'})
    apps = ET.SubElement(package, f'{{{FOUNDATION}}}Applications')
    app = ET.SubElement(apps, f'{{{FOUNDATION}}}Application', {'Id': 'Yasomi', 'Executable': EDITIONS[edition], 'EntryPoint': 'Windows.FullTrustApplication'})
    ET.SubElement(app, f'{{{UAP}}}VisualElements', {'DisplayName': f'Yasomi {edition.capitalize()}', 'Description': 'Yasomi native image discovery', 'BackgroundColor': '#000000', 'Square150x150Logo': 'YasomiPackageAssets/Square150x150Logo.png', 'Square44x44Logo': 'YasomiPackageAssets/Square44x44Logo.png'})
    caps = ET.SubElement(package, f'{{{FOUNDATION}}}Capabilities')
    ET.SubElement(caps, f'{{{RESCAP}}}Capability', {'Name': 'runFullTrust'})
    ET.ElementTree(package).write(stage / 'AppxManifest.xml', encoding='utf-8', xml_declaration=True)
    shutil.copyfile(pathlib.Path(__file__).resolve().parents[1] / 'LICENSE', stage / 'YASOMI-LICENSE')
    return stage


def build(stage: pathlib.Path, output: pathlib.Path, tool: pathlib.Path, edition: str, version: str, architecture: str):
    package = output / f'yasomi-{edition}-{version}-windows-{architecture}-unsigned.msix'
    if package.exists():
        raise ValueError('Refusing to overwrite an existing MSIX package')
    result = subprocess.run([str(tool), 'pack', '/no', '/d', str(stage.resolve()), '/p', str(package.resolve())], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace')
    (output / 'makeappx.log').write_text(result.stdout, encoding='utf-8')
    if result.returncode:
        raise RuntimeError(f'MakeAppx rejected the package; inspect {output / "makeappx.log"}')
    with package.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    (output / 'SHA256SUMS').write_text(f'{digest}  {package.name}\n', encoding='utf-8')
    (output / 'msix-assets.json').write_text(json.dumps({'schema': 1, 'edition': edition, 'version': version, 'platform': 'windows', 'architecture': architecture, 'file': package.name, 'bytes': package.stat().st_size, 'sha256': digest, 'signing': 'unsigned', 'production_release': False}, indent=2), encoding='utf-8')
    return package


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=pathlib.Path)
    parser.add_argument('output', type=pathlib.Path)
    parser.add_argument('--edition', choices=EDITIONS, required=True)
    parser.add_argument('--version', required=True)
    parser.add_argument('--arch', choices=ARCHITECTURES, required=True)
    parser.add_argument('--publisher', required=True, help='Exact signing-certificate subject; use an explicit Development identity for unsigned tests')
    parser.add_argument('--makeappx', type=pathlib.Path)
    args = parser.parse_args()
    stage = prepare(args.bundle, args.output, args.edition, args.version, args.arch, args.publisher)
    if args.makeappx:
        build(stage, args.output, args.makeappx, args.edition, args.version, args.arch)
