#!/bin/bash
# Compute is deliberately restricted to hosted Actions runners.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
mode=$1
input=$(realpath "$2")
output=$(realpath -m "$3")
edition=$4
version=$5
[[ "$edition" == rust || "$edition" == flutter ]]
mkdir -p "$output/qa"
command="yasomi-$edition"
executable=yasomi-desktop
[[ "$edition" == rust ]] || executable=yasomi_desktop
repo=$PWD
case "$mode" in
deb)
    upgrade_version=$(python -c 'import sys; p=list(map(int,sys.argv[1].split("-")[0].split("+")[0].split("."))); p[2]+=1; print(".".join(map(str,p)))' "$version")
    python scripts/linux_packages.py "$input/rootfs/usr/lib/$command" "$output/qa-upgrade" --edition "$edition" --version "$upgrade_version" --arch x86_64 --deb
    # Run package-manager mutations only inside this disposable runner container.
    docker run --rm -e EDITION="$edition" -e GITHUB_ACTIONS=true \
      -v "$input:/input:ro" -v "$output/qa:/qa" -v "$output/qa-upgrade:/upgrade:ro" \
      -v "$repo/scripts:/checks:ro" ubuntu:26.04 bash -euc '
        apt-get update -qq
        DEBIAN_FRONTEND=noninteractive apt-get install -y -qq /input/*.deb xvfb xauth xdotool imagemagick libgl1-mesa-dri
        executable=yasomi-desktop
        [[ "$EDITION" == rust ]] || executable=yasomi_desktop
        bash /checks/actions_smoke_linux.sh "$EDITION" "/usr/bin/yasomi-$EDITION" /qa/installed-deb.png
        printf preserved > "/usr/lib/yasomi-$EDITION/qa-preferences.json"
        dpkg -i /upgrade/*.deb
        test "$(dpkg-query -W -f='\''${Version}'\'' "yasomi-$EDITION")" = "$(dpkg-deb -f /upgrade/*.deb Version)"
        bash /checks/actions_smoke_linux.sh "$EDITION" "/usr/bin/yasomi-$EDITION" /qa/upgraded-deb.png
        apt-get remove -y "yasomi-$EDITION"
        test ! -f "/usr/lib/yasomi-$EDITION/$executable"
        test "$(cat "/usr/lib/yasomi-$EDITION/qa-preferences.json")" = preserved
      '
    ;;
rpm)
    cp "$input"/rpmbuild/RPMS/*/*.rpm "$output/"
    docker run --rm -e EDITION="$edition" -e GITHUB_ACTIONS=true \
      -v "$output:/output" -v "$repo/scripts:/checks:ro" fedora:45 bash -euc '
        dnf install -y /output/*.rpm xorg-x11-server-Xvfb xorg-x11-xauth xdotool ImageMagick mesa-dri-drivers libwayland-client libwayland-cursor libwayland-egl mesa-libEGL mesa-libGL
        # Candidates are deliberately unsigned: validate digests without making
        # a publisher-signature assertion under Fedora's stricter RPM policy.
        rpm --checksig --nosignature /output/*.rpm
        bash /checks/actions_smoke_linux.sh "$EDITION" "/usr/bin/yasomi-$EDITION" /output/qa/installed-rpm.png
        printf preserved > "/usr/lib/yasomi-$EDITION/qa-preferences.json"
        dnf remove -y "yasomi-$EDITION"
        test "$(cat "/usr/lib/yasomi-$EDITION/qa-preferences.json")" = preserved
      '
    ;;
arch)
    cp "$input/PKGBUILD" "$input/rootfs.tar.gz" "$output/"
    docker run --rm -e EDITION="$edition" -v "$output:/output" \
      -v "$repo/scripts:/checks:ro" archlinux:base bash -euc '
        pacman -Syu --noconfirm --needed base-devel xorg-server-xvfb xorg-xauth xdotool imagemagick
        useradd -m builder
        mkdir /home/builder/package
        cp /output/PKGBUILD /output/rootfs.tar.gz /home/builder/package/
        chown -R builder:builder /home/builder/package
        cd /home/builder/package
        source PKGBUILD
        pacman -S --noconfirm --needed "${depends[@]}"
        su builder -c "cd /home/builder/package && makepkg --noconfirm --nodeps"
        cp yasomi-*.pkg.tar.zst /output/
        pacman -U --noconfirm "yasomi-$EDITION-$pkgver-$pkgrel-x86_64.pkg.tar.zst"
        bash /checks/actions_smoke_linux.sh "$EDITION" "/usr/bin/yasomi-$EDITION" /output/qa/installed-arch.png
        pacman -R --noconfirm "yasomi-$EDITION"
      '
    ;;
appimage)
    sudo apt-get update -qq
    sudo apt-get install -y squashfs-tools desktop-file-utils
    mkdir "$output/tools"
    python scripts/actions_appimage_tools.py "$output/tools"
    cp -a "$input/$command.AppDir" "$output/"
    chmod +x "$output/$command.AppDir/AppRun" "$output/$command.AppDir/usr/bin/$command" "$output/$command.AppDir/usr/lib/$command/$executable"
    APPIMAGE_EXTRACT_AND_RUN=1 ARCH=x86_64 "$output/tools/appimagetool-x86_64.AppImage" \
      --runtime-file "$output/tools/runtime-x86_64" --mksquashfs-opt -processors --mksquashfs-opt 2 \
      "$output/$command.AppDir" "$output/$command-$version-x86_64-unsigned.AppImage"
    docker run --rm -e EDITION="$edition" -e APPIMAGE_EXTRACT_AND_RUN=1 \
      -v "$output:/output" -v "$repo/scripts:/checks:ro" ubuntu:26.04 bash -euc '
        apt-get update -qq
        DEBIAN_FRONTEND=noninteractive apt-get install -y -qq xvfb xauth xdotool imagemagick libfontconfig1 fonts-dejavu-core libxkbcommon0 libxkbcommon-x11-0 libwayland-client0 libx11-6 libxcursor1 libxi6 libxrandr2 libxinerama1 libegl1 libgl1 libgl1-mesa-dri libdbus-1-3 libgtk-3-0
        image=$(find /output -maxdepth 1 -name "*.AppImage" -type f)
        bash /checks/actions_smoke_linux.sh "$EDITION" "$image" /output/qa/appimage.png
      '
    ;;
flatpak)
    sudo apt-get update -qq
    sudo apt-get install -y flatpak xvfb xauth dbus-x11 librsvg2-common
    mkdir "$output/flatpak-build"
    cp -a "$input/rootfs/usr" "$output/flatpak-build/files"
    chmod +x "$output/flatpak-build/files/bin/$command" "$output/flatpak-build/files/lib/$command/$executable"
    app_id="org.yasomi.ImageSearch.${edition^}"
    # Export the shared original PNG. It validates without optional SVG loaders.
    rm "$output/flatpak-build/files/share/icons/hicolor/scalable/apps/$app_id.svg"
    printf '[Application]\nname=%s\nruntime=org.freedesktop.Platform/x86_64/26.08\nsdk=org.freedesktop.Sdk/x86_64/26.08\ncommand=%s\n' "$app_id" "$command" > "$output/flatpak-build/metadata"
    flatpak build-finish --share=network --socket=wayland --socket=fallback-x11 --share=ipc --device=dri --talk-name=org.freedesktop.secrets "$output/flatpak-build"
    flatpak build-export "$output/flatpak-repo" "$output/flatpak-build"
    flatpak build-bundle "$output/flatpak-repo" "$output/$command-$version-x86_64-unsigned.flatpak" "$app_id"
    flatpak remote-add --user --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
    flatpak install --user --assumeyes --noninteractive --no-related flathub org.freedesktop.Platform//26.08
    flatpak install --user --assumeyes --noninteractive --no-deps "$output/"*.flatpak
    if [[ "$edition" == rust ]]; then
      mkdir -p "$output/qa"
      xvfb-run -a dbus-run-session -- env SLINT_BACKEND=winit-software flatpak run --user --unshare=network --filesystem="$output/qa" "$app_id" --smoke-test --snapshot "$output/qa/flatpak.png"
    else
      sudo apt-get install -y xdotool imagemagick
      # A fresh Xvfb server contains only this installed app's windows. Capture
      # the mapped native window, then stop only our just-installed Flatpak ID.
      xvfb-run -a dbus-run-session -- bash -euo pipefail -c '
        flatpak run --user --unshare=network "$1" &
        trap '\''flatpak kill "$1" 2>/dev/null || true'\'' EXIT
        window=""
        for attempt in $(seq 1 120); do
          window=$(xdotool search --onlyvisible --name "^(Yasomi|yasomi)" 2>/dev/null | head -1 || true)
          [[ -z "$window" ]] || break
          sleep .25
        done
        test -n "$window"
        sleep 1
        import -window "$window" "$2"
        test -s "$2"
      ' bash "$app_id" "$output/qa/flatpak.png"
    fi
    flatpak uninstall --user --assumeyes "$app_id"
    ;;
*) exit 2 ;;
esac
cp "$input/source-provenance.json" "$output/source-provenance.json"
python scripts/actions_package_inventory.py "$output"
