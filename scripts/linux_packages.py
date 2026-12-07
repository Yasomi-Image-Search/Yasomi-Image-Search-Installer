"""Prepare native Linux package trees and build formats with installed tooling.

Input must be an actual ELF client bundle. This script never downloads build tools.
Run runtime/dependency and clean-install tests on the target distribution before release.
"""
import argparse
import hashlib
import json
import pathlib
import re
import shutil
import subprocess
import tarfile
from bundle import reject_secrets

ARCHES = {'x86_64': (62, 'amd64'), 'aarch64': (183, 'arm64')}
EXECUTABLES = {'rust': 'yasomi-desktop', 'flutter': 'yasomi_desktop'}


def minimum_glibc(files):
    versions = []
    for path in files:
        if not path.is_file():
            continue
        with path.open('rb') as stream:
            if stream.read(4) != b'\x7fELF':
                continue
            stream.seek(0)
            tail = b''
            while chunk := stream.read(1024 * 1024):
                data = tail + chunk
                versions.extend((int(a), int(b)) for a, b in re.findall(rb'GLIBC_(\d{1,3})\.(\d{1,3})', data))
                tail = data[-32:]
    return '.'.join(map(str, max(versions))) if versions else None


def checked_files(bundle: pathlib.Path, executable: str, architecture: str):
    if architecture not in ARCHES or not bundle.is_dir():
        raise ValueError('A native bundle and supported Linux architecture are required')
    files = sorted(bundle.rglob('*'))
    for path in [bundle, *files]:
        reject_secrets(path.relative_to(bundle))
        if path.is_symlink() or path.is_junction():
            raise ValueError('Package bundles must not contain links or junctions')
        if any(c.is_symlink() or c.is_junction() for c in path.parents):
            raise ValueError('Package bundle ancestors must not be links')
        if any(part in ('.', '..') or any(c in part for c in '\\:\n\r') for part in path.relative_to(bundle).parts):
            raise ValueError('Unsafe bundle path')
    with (bundle / executable).open('rb') as stream:
        header = stream.read(20)
    if len(header) < 20 or header[:6] != b'\x7fELF\x02\x01' or int.from_bytes(header[18:20], 'little') != ARCHES[architecture][0]:
        raise ValueError('Client executable must be a matching 64-bit little-endian Linux ELF')
    return files


def prepare(bundle: pathlib.Path, output: pathlib.Path, edition: str, version: str, architecture: str):
    if edition not in EXECUTABLES or not re.fullmatch(r'\d+\.\d+\.\d+(?:-[0-9A-Za-z.]+)?', version):
        raise ValueError('Invalid edition or semantic package version')
    executable = EXECUTABLES[edition]
    files = checked_files(bundle, executable, architecture)
    glibc = minimum_glibc(files)
    if bundle.resolve() in output.resolve().parents:
        raise ValueError('Output must not be inside the source bundle')
    if output.exists():
        raise ValueError('Output directory must not already exist')
    output.mkdir(parents=True)
    root = output / 'rootfs'
    library = root / 'usr/lib' / f'yasomi-{edition}'
    shutil.copytree(bundle, library)
    for path in library.rglob('*'):
        if path.is_dir():
            path.chmod(0o755)
        else:
            # Native shared objects and executable need executable permission; data does not.
            path.chmod(0o755 if path.name == executable or '.so' in path.name else 0o644)
    command = f'yasomi-{edition}'
    (root / 'usr/bin').mkdir(parents=True)
    launcher = root / 'usr/bin' / command
    launcher.write_text(f'#!/bin/sh\nexec "$(dirname "$0")/../lib/{command}/{executable}" "$@"\n', encoding='utf-8', newline='\n')
    launcher.chmod(0o755)
    app_id = 'org.yasomi.ImageSearch.' + edition.capitalize()
    applications = root / 'usr/share/applications'
    applications.mkdir(parents=True)
    desktop = f'[Desktop Entry]\nType=Application\nName=Yasomi {edition.capitalize()}\nComment=Private image discovery\nExec={command}\nIcon={app_id}\nCategories=Graphics;Photography;\nTerminal=false\n'
    (applications / f'{app_id}.desktop').write_text(desktop, encoding='utf-8')
    icons = root / 'usr/share/icons/hicolor/scalable/apps'
    icons.mkdir(parents=True)
    icon = '<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256"><rect width="256" height="256" rx="56" fill="#080808"/><path d="M58 62h38l32 53 32-53h38l-52 88v44h-36v-44z" fill="#8b5cf6"/><circle cx="195" cy="61" r="11" fill="#c084fc"/></svg>\n'
    (icons / f'{app_id}.svg').write_text(icon, encoding='utf-8')
    raster = root / 'usr/share/icons/hicolor/256x256/apps'
    raster.mkdir(parents=True)
    shutil.copyfile(pathlib.Path(__file__).resolve().parents[1] / 'assets/yasomi-mark.png', raster / f'{app_id}.png')
    license_dir = root / 'usr/share/licenses' / command
    license_dir.mkdir(parents=True)
    shutil.copyfile(pathlib.Path(__file__).resolve().parents[1] / 'LICENSE', license_dir / 'LICENSE')
    archive = output / 'rootfs.tar.gz'
    with tarfile.open(archive, 'w:gz') as tar:
        tar.add(root / 'usr', arcname='usr')
    with archive.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    (output / 'PKGBUILD').write_text(f'''# Generated binary repackaging recipe; retain corresponding source and notices.
pkgname={command}
pkgver={version.replace('-', '_')}
pkgrel=1
pkgdesc='Yasomi native image discovery ({edition})'
arch=('{architecture}')
url='https://github.com/Yasomi-Image-Search'
license=('GPL-3.0-or-later')
depends=('fontconfig' 'ttf-dejavu' 'libxkbcommon' 'libxkbcommon-x11' 'wayland' 'libx11' 'libxcursor' 'libxi' 'libxrandr' 'libxinerama' 'libglvnd' 'dbus'{" 'gtk3'" if edition == 'flutter' else ''})
source=('rootfs.tar.gz')
sha256sums=('{digest}')
noextract=('rootfs.tar.gz')
package() {{
    bsdtar -xf "$srcdir/rootfs.tar.gz" -C "$pkgdir"
}}
''', encoding='utf-8')
    rpm_version, _, prerelease = version.partition('-')
    rpm_release = '0.' + prerelease if prerelease else '1'
    (output / f'{command}.spec').write_text(f'''Name: {command}
Version: {rpm_version}
Release: {rpm_release}%{{?dist}}
Summary: Yasomi native image discovery ({edition})
License: GPL-3.0-or-later
URL: https://github.com/Yasomi-Image-Search
Source0: rootfs.tar.gz
BuildArch: {architecture}
Requires: libXcursor.so.1()(64bit), libXi.so.6()(64bit), libXrandr.so.2()(64bit), libXinerama.so.1()(64bit), libxkbcommon-x11.so.0()(64bit)
Requires: dejavu-sans-fonts
{"Requires: libGLESv2.so.2()(64bit)" if edition == 'flutter' else ''}
%description
Yasomi image discovery. Original media licenses and attribution apply.
%prep
%build
%install
mkdir -p %{{buildroot}}
tar -xzf %{{SOURCE0}} -C %{{buildroot}}
%files
/usr/bin/{command}
/usr/lib/{command}
/usr/share/applications/{app_id}.desktop
/usr/share/icons/hicolor/scalable/apps/{app_id}.svg
/usr/share/icons/hicolor/256x256/apps/{app_id}.png
%license /usr/share/licenses/{command}/LICENSE
''', encoding='utf-8')
    # Flatpak's builder performs actual runtime linking/validation. Prebuilt clients
    # must be built against an SDK no newer than the selected runtime.
    flatpak = {'app-id': app_id, 'runtime': 'org.freedesktop.Platform', 'runtime-version': '26.08',
               'sdk': 'org.freedesktop.Sdk', 'command': command,
               'finish-args': ['--share=network', '--socket=wayland', '--socket=fallback-x11', '--share=ipc', '--device=dri', '--talk-name=org.freedesktop.secrets'],
               'modules': [{'name': command, 'buildsystem': 'simple',
                            'build-commands': ['mkdir -p /app', 'cp -a usr/. /app/'],
                            'sources': [{'type': 'dir', 'path': 'rootfs'}]}]}
    (output / f'{app_id}.json').write_text(json.dumps(flatpak, indent=2), encoding='utf-8')
    appdir = output / f'{command}.AppDir'
    shutil.copytree(root, appdir)
    (appdir / f'{app_id}.desktop').write_text(desktop, encoding='utf-8')
    (appdir / f'{app_id}.svg').write_text(icon, encoding='utf-8')
    shutil.copyfile(raster / f'{app_id}.png', appdir / f'{app_id}.png')
    apprun = appdir / 'AppRun'
    apprun.write_text(f'#!/bin/sh\nexec "$(dirname "$0")/usr/bin/{command}" "$@"\n', encoding='utf-8', newline='\n')
    apprun.chmod(0o755)
    dependencies = ('libc6' + (f' (>= {glibc})' if glibc else '')) + ', libfontconfig1, fonts-dejavu-core, libxkbcommon0, libxkbcommon-x11-0, libwayland-client0, libx11-6, libxcursor1, libxi6, libxrandr2, libxinerama1, libegl1, libgl1, libdbus-1-3'
    if edition == 'flutter':
        dependencies += ', libgtk-3-0, libgles2'
    control = f'Package: {command}\nVersion: {version}\nArchitecture: {ARCHES[architecture][1]}\nMaintainer: Yasomi Image Search contributors\nSection: graphics\nPriority: optional\nDepends: {dependencies}\nHomepage: https://github.com/Yasomi-Image-Search\nDescription: Native privacy-oriented image discovery ({edition})\n Original creator attribution and provider usage terms apply.\n'
    (output / 'debian-control').write_text(control, encoding='utf-8')
    (output / 'package-info.json').write_text(json.dumps({'client': edition, 'version': version, 'architecture': architecture, 'signed': False, 'minimum_glibc': glibc, 'rootfs_sha256': digest}, indent=2), encoding='utf-8')
    return root


def build_formats(output: pathlib.Path, edition: str, version: str, architecture: str, deb=False, rpm=False, arch=False, appimagetool=None, flatpak=False):
    output = output.resolve()
    if deb:
        tree = output / 'deb-root'
        shutil.copytree(output / 'rootfs', tree)
        (tree / 'DEBIAN').mkdir()
        shutil.copyfile(output / 'debian-control', tree / 'DEBIAN/control')
        subprocess.run(['dpkg-deb', '--root-owner-group', '--build', str(tree), str(output / f'yasomi-{edition}_{version}_{ARCHES[architecture][1]}.deb')], check=True)
    if rpm:
        top = output / 'rpmbuild'
        for folder in ['BUILD', 'BUILDROOT', 'RPMS', 'SOURCES', 'SPECS', 'SRPMS']:
            (top / folder).mkdir(parents=True)
        shutil.copyfile(output / 'rootfs.tar.gz', top / 'SOURCES/rootfs.tar.gz')
        subprocess.run(['rpmbuild', '--define', f'_topdir {top}', '-bb', str(output / f'yasomi-{edition}.spec')], check=True)
    if arch:
        subprocess.run(['makepkg', '--noconfirm', '--nodeps'], cwd=output, check=True)
    if appimagetool:
        subprocess.run([str(pathlib.Path(appimagetool).resolve()), str(output / f'yasomi-{edition}.AppDir'), str(output / f'yasomi-{edition}-{version}-{architecture}-unsigned.AppImage')], check=True)
    if flatpak:
        app_id = 'org.yasomi.ImageSearch.' + edition.capitalize()
        build = output / 'flatpak-build'
        shutil.copytree(output / 'rootfs/usr', build / 'files')
        (build / 'files/share/icons/hicolor/scalable/apps' / f'{app_id}.svg').unlink()
        (build / 'metadata').write_text(f'[Application]\nname={app_id}\nruntime=org.freedesktop.Platform/{architecture}/26.08\nsdk=org.freedesktop.Sdk/{architecture}/26.08\ncommand=yasomi-{edition}\n', encoding='utf-8')
        subprocess.run(['flatpak', 'build-finish', '--share=network', '--socket=wayland', '--socket=fallback-x11', '--share=ipc', '--device=dri', '--talk-name=org.freedesktop.secrets', 'flatpak-build'], cwd=output, check=True)
        subprocess.run(['flatpak', 'build-export', 'flatpak-repo', 'flatpak-build'], cwd=output, check=True)
        subprocess.run(['flatpak', 'build-bundle', 'flatpak-repo', f'yasomi-{edition}-{version}-{architecture}-unsigned.flatpak', app_id], cwd=output, check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=pathlib.Path)
    parser.add_argument('output', type=pathlib.Path)
    parser.add_argument('--edition', choices=EXECUTABLES, required=True)
    parser.add_argument('--version', required=True)
    parser.add_argument('--arch', choices=ARCHES, required=True)
    parser.add_argument('--deb', action='store_true')
    parser.add_argument('--rpm', action='store_true')
    parser.add_argument('--arch-package', action='store_true')
    parser.add_argument('--appimagetool', help='Independently verified installed appimagetool executable')
    parser.add_argument('--flatpak', action='store_true')
    args = parser.parse_args()
    prepare(args.bundle, args.output, args.edition, args.version, args.arch)
    build_formats(args.output, args.edition, args.version, args.arch, args.deb, args.rpm, args.arch_package, args.appimagetool, args.flatpak)
