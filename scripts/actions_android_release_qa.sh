#!/bin/bash
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
export PATH="$ANDROID_HOME/platform-tools:$ANDROID_HOME/cmdline-tools/latest/bin:$ANDROID_HOME/emulator:$PATH"
export ANDROID_AVD_HOME="$RUNNER_TEMP/yasomi-release-avd-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
export YASOMI_ANDROID_SERIAL=emulator-5556
mkdir -p "$ANDROID_AVD_HOME" android-release-qa
sdkmanager 'system-images;android-35;google_apis;x86_64' emulator platform-tools 'build-tools;36.0.0'
echo no | avdmanager create avd --name yasomi-release-ci --path "$ANDROID_AVD_HOME/device" --package 'system-images;android-35;google_apis;x86_64' --device pixel_6
printf '\nhw.lcd.width=720\nhw.lcd.height=1280\nhw.lcd.density=320\n' >> "$ANDROID_AVD_HOME/device/config.ini"
if [ -e /dev/kvm ]; then sudo chmod a+rw /dev/kvm; fi
emulator -avd yasomi-release-ci -port 5556 -memory 2048 -cores 2 -no-window -gpu swiftshader_indirect -no-audio -no-snapshot -no-boot-anim > android-release-qa/emulator.log 2>&1 &
emulator_pid=$!
cleanup() {
    adb -s "$YASOMI_ANDROID_SERIAL" emu kill || true
    wait "$emulator_pid" || true
}
trap cleanup EXIT
timeout 180 adb -s "$YASOMI_ANDROID_SERIAL" wait-for-device
timeout 180 bash -c 'until adb -s "$YASOMI_ANDROID_SERIAL" shell getprop sys.boot_completed | tr -d "\r" | grep -q 1; do sleep 2; done'
adb -s "$YASOMI_ANDROID_SERIAL" shell input keyevent 82
adb -s "$YASOMI_ANDROID_SERIAL" shell wm dismiss-keyguard
# Wait for package-manager boot work before loading the release process.
timeout 120 adb -s "$YASOMI_ANDROID_SERIAL" shell cmd package wait-for-handler --timeout 100000
python scripts/android_release_qa.py "${1:-working-release}" android-release-qa
