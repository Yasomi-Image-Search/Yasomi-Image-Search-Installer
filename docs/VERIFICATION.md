# Installer verification

Verified locally on Windows MSVC, 2026-12-02, with Rust 1.99.1 and Slint 1.19.1. Source version 0.1.0 is development metadata, not a published release.

| Check | Actual result |
| --- | --- |
| `cargo fmt --all --check` | Passed |
| `cargo clippy --locked --all-targets -- -D warnings` | Passed |
| `cargo test --locked` | 18 passed across installation/security, signed updates, isolated shortcuts, Slint initialization and process-level lifecycle; 1 registry test remains opt-in |
| `cargo test --locked --no-default-features` | Headless installation/security/process lifecycle and Windows shortcut tests passed |
| `python -m unittest discover -s scripts -p 'test_*.py'` | 16 passed |
| `cargo build --locked --release` | Native setup/package/install/update tools built |
| Native `--smoke-test --snapshot` | Software and FemtoVG processes awaited and exited 0; actual framebuffer PNGs captured |
| RustSec cargo-audit 0.23.0 | 0 vulnerabilities; 7 upstream maintenance warnings, retained in `evidence/installer-audit.json` |
| Windows SDK MakeAppx 10.0.26100.0 | Created unsigned MSIX candidates with semantic validation enabled; not installed |

The first remote Linux run at `aa1b6c7` compiled and passed deterministic tests but failed the X11 smoke because `libxkbcommon-x11.so` was missing. The queued workflow now installs `libxkbcommon-x11-dev` and keeps matrix checks independent. A new successful remote run is still required; local Windows results do not prove Linux GUI behavior.

The process-level test compiles a minimal native test client and invokes the real `yasomi-package` and `yasomi-install` executables. It authenticates an offline signed package, installs and launches it, upgrades while retaining a backup, rejects tampered bytes without altering the installed program, requires an explicit uninstall confirmation argument and preserves untracked preferences. This is stronger than a parser-only fixture but is not a complete graphical client or self-uninstaller UI test.

Windows shortcut tests create actual `.lnk` files only in temporary test directories. Repeated creation preserves installer ownership across upgrades; cleanup removes only recorded unchanged links pointing to the expected executable. Existing/user-modified links and forged outside paths are preserved. Testing found and fixed an actual mixed-separator COM target mismatch and an unavailable PowerShell hashing cmdlet.

The two `screenshots/setup-windows-*.png` files are real native renderer output, inspected for contrast and clipping. The destination was explicitly set to the noninstalled QA path `C:\Yasomi-QA\Applications`; no personal user directory is published. Offline import details are hidden normally, and the form scrolls when expanded or resized. Slint snapshots do not establish complete assistive-technology, high-DPI or physical-input coverage.

## Preserved Rust client candidates

The exact desktop revision `38fe64cd13493868620ce45b4fa0099a454209af` and its verified executable were preserved before further client changes. Both the portable ZIP and real MSIX contain executable SHA-256 `edf77a470c0ebac67a95defa2c367322630ee3b1ad9f302aefcd5f3926d7527e`. Paths, sizes, archive hashes and unresolved gates are recorded in `evidence/rust-windows-candidates.json`. Corresponding client source is preserved locally at `dist/inputs/rust-38fe64c/source.zip`; the client lockfile pins its engine dependency.

The Windows notice inventory found packaged notices for 385 of 398 resolved target packages. The remaining 13 require manual distribution review. The payload includes the client's dependency SBOM and the collected notices. The executable imports the Universal CRT and `VCRUNTIME140.dll`, so clean-machine distribution must satisfy those Microsoft runtime prerequisites. No runtime redistribution license or successful clean-machine installation is inferred from this machine's installed runtime.

The MSIX is unsigned and has no `AppxSignature.p7x`; it has not been installed or given a development certificate. Portable and MSIX candidate generation do not constitute a production release. Production signing/trust, missing notices, clean-machine behavior, real Linux/Android packages, self-uninstall from an installed copy and live signed-update tests remain separate gates.

## Real native client lifecycle

The opt-in test `real_native_client_install_render_upgrade_and_uninstall` passed with the preserved `38fe64c` Windows Rust executable and its independently recorded SHA-256. It signed an isolated offline package using a test-only trust anchor, installed the actual client, awaited its native software-renderer smoke process from the installed path, upgraded it, verified the backup preference file, rejected a corrupted client payload, then uninstalled while preserving untracked preferences. This checks an installed actual client on the development machine; it does not establish clean-machine prerequisites, physical UI input or graphical self-uninstall.

Set `YASOMI_NATIVE_CLIENT_EXE` and `YASOMI_NATIVE_CLIENT_SHA256`, then run `cargo test --locked --test process_lifecycle real_native_client_install_render_upgrade_and_uninstall -- --ignored --nocapture`. Regular CI excludes this explicit artifact-dependent test. Windows CI now explicitly awaits each native GUI smoke process before collecting snapshots.

Windows CI exposed a real DOS short-path mismatch: WScript expanded the runner's `RUNNER~1` TEMP alias while shortcut ownership retained the short form. Shortcut identity now normalizes existing ancestors and captures the canonical installation path before deletion. The real COM regression also removes the target directory before shortcut cleanup and passes locally. Collection tests now cover the real native artifact layout (`target/release` alongside screenshots), normalize its executable for packaging and reject ambiguous duplicates.
