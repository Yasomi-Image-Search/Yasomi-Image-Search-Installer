#!/bin/sh
# Run only in a disposable container with matching installed runtime dependencies.
set -eu
test "${YASOMI_DISPOSABLE_CONTAINER:-}" = 1
test -f /.dockerenv
test "$(id -u)" = 0
initial=$1
upgrade=$2
qa=$3
mkdir -p "$qa"
dpkg -i "$initial"
timeout 60 xvfb-run -a env SLINT_BACKEND=winit-software /usr/bin/yasomi-rust --smoke-test --snapshot "$qa/installed-deb-software.png"
test ! -e /usr/lib/yasomi-rust/qa-preferences.json
printf preserved > /usr/lib/yasomi-rust/qa-preferences.json
dpkg -i "$upgrade"
test "$(dpkg-query -W -f='${Version}' yasomi-rust)" = 0.2.0
timeout 60 xvfb-run -a env LIBGL_ALWAYS_SOFTWARE=1 SLINT_BACKEND=winit-femtovg /usr/bin/yasomi-rust --smoke-test --snapshot "$qa/installed-deb-femtovg.png"
dpkg -r yasomi-rust
test ! -f /usr/lib/yasomi-rust/yasomi-desktop
test "$(cat /usr/lib/yasomi-rust/qa-preferences.json)" = preserved
printf 'REAL_DEB_LIFECYCLE_PASSED\n'
