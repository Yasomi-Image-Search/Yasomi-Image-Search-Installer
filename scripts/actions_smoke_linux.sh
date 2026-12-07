#!/bin/bash
# Hosted-runner/container smoke for an explicitly collected, owned client.
set -euo pipefail
edition=$1
executable=$2
snapshot=$3
mkdir -p "$(dirname "$snapshot")"
if [[ "$edition" == rust ]]; then
    timeout 60 xvfb-run -a env SLINT_BACKEND=winit-software "$executable" --smoke-test --snapshot "$snapshot"
else
    # Require the client's real engine/first-frame smoke entry point as well as
    # a mapped window and framebuffer; the command must exit successfully.
    xvfb-run -a bash -euo pipefail -c '
        LIBGL_ALWAYS_SOFTWARE=1 "$1" --yasomi-smoke-test &
        client_pid=$!
        trap '\''kill "$client_pid" 2>/dev/null || true'\'' EXIT
        window=""
        for attempt in $(seq 1 120); do
            kill -0 "$client_pid"
            window=$(xdotool search --onlyvisible --pid "$client_pid" 2>/dev/null | head -1 || true)
            [[ -z "$window" ]] || break
            sleep .25
        done
        test -n "$window"
        sleep 1
        import -window "$window" "$2"
        test -s "$2"
        wait "$client_pid"
    ' bash "$executable" "$snapshot"
fi
test -s "$snapshot"
