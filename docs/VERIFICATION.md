# Installer verification

This document preserves historical local evidence. Current hosted workflow gates and format-specific results are tracked in [HOSTED-VERIFICATION.md](HOSTED-VERIFICATION.md). These historical candidates predate the current dependency security minimums and are not final release candidates.

Verified locally on Windows MSVC, 2026-12-02, with Rust 1.99.1 and Slint 1.19.1. Source version 0.1.0 is development metadata, not a published release.

| Check | Actual result |
| --- | --- |
| `cargo fmt --all --check` | Passed |
| `cargo clippy --locked --all-targets -- -D warnings` | Passed |
| `cargo test --locked` | 18 passed across installation/security, signed updates, isolated shortcuts, Slint initialization and process-level lifecycle; 1 registry test remains opt-in |
| `cargo test --locked --no-default-features` | Headless installation/security/process lifecycle and Windows shortcut tests passed |
| `python -m unittest discover -s scripts -p 'test_*.py'` | 19 passed |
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

The MSIX is unsigned and has no `AppxSignature.p7x`; it has not been installed or given a development certificate. Portable and MSIX candidate generation do not constitute a production release. Production signing/trust, missing notices, clean-machine behavior, Android runtime/signing, self-uninstall from an installed copy and live signed-update tests remain separate gates.

## Real native client lifecycle

The opt-in test `real_native_client_install_render_upgrade_and_uninstall` passed with the preserved `38fe64c` Windows Rust executable and its independently recorded SHA-256. It signed an isolated offline package using a test-only trust anchor, installed the actual client, awaited its native software-renderer smoke process from the installed path, upgraded it, verified the backup preference file, rejected a corrupted client payload, then uninstalled while preserving untracked preferences. This checks an installed actual client on the development machine; it does not establish clean-machine prerequisites, physical UI input or graphical self-uninstall.

Set `YASOMI_NATIVE_CLIENT_EXE` and `YASOMI_NATIVE_CLIENT_SHA256`, then run `cargo test --locked --test process_lifecycle real_native_client_install_render_upgrade_and_uninstall -- --ignored --nocapture`. Regular CI excludes this explicit artifact-dependent test. Windows CI now explicitly awaits each native GUI smoke process before collecting snapshots.

Windows CI exposed a real DOS short-path mismatch: WScript expanded the runner's `RUNNER~1` TEMP alias while shortcut ownership retained the short form. Shortcut identity now normalizes existing ancestors and captures the canonical installation path before deletion. The real COM regression also removes the target directory before shortcut cleanup and passes locally. Collection tests now cover the real native artifact layout (`target/release` alongside screenshots), normalize its executable for packaging and reject ambiguous duplicates.

## Central real Linux and Flutter candidates

The exact successful Rust desktop Linux workflow 46880714485 supplied source revision 38fe64c. Actual DEB, RPM, Arch package, AppImage and Flatpak files were built centrally. All thirteen preserved Linux/Flutter/Android asset paths, sizes, SHA-256 values, source revisions, container image digests and AppImage tool digests are recorded in evidence/central-candidates.json. These are unsigned development candidates, not published releases.

| Format | Actual validation |
| --- | --- |
| DEB | Installed on matching Ubuntu 26.04, rendered software and FemtoVG under Xvfb, upgraded 0.1.0 to 0.2.0, removed; untracked preference file remained. Repeatable guarded script: scripts/verify_linux_deb.sh. |
| Arch package + PKGBUILD | Built as an unprivileged user with makepkg, installed using pacman, native software rendering passed, package removed. |
| AppImage | Built using official AppImage tooling/runtime whose downloaded bytes matched GitHub asset SHA-256 digests; extract-and-run software rendering passed on Ubuntu 26.04. |
| RPM | Real rpmbuild output; rpm digest validation and explicit/ELF dependency inspection passed. Installation on a matching RPM distribution remains untested. |
| Flatpak | Standard prebuilt files/metadata, build-finish/export/bundle, no-deps installation and metadata inspection passed. Offline sandboxed software rendering and an actual framebuffer capture passed as an unprivileged user in a disposable container using only a container-local seccomp adjustment. Network was disconnected and explicitly unshared; only the QA output directory was added as a filesystem permission. Default Docker user-namespace denial was resolved without privileged mode, extra capabilities or host changes. Document-portal FUSE/full-session integration remains untested. The owned generated icon was exported using the standard icon-validator --disable-sandbox switch; application permissions remain the recorded network/display/Secret Service set. Runtime 26.08 is declared; no compiler SDK was downloaded or claimed tested. |
| Flutter Windows ZIP/MSIX | Preserved full Windows bundles from pushed source 9079353/engine4f19411 and final source b5b713c/engine3a09aec. Every original executable, DLL, Flutter asset and data/app.so hash was checked inside both packages. MakeAppx semantic validation passed. MSIX has no signature and was not installed. |

Linux runtime tests found two material packaging requirements: the CI binary references glibc 2.43, and dynamically loaded X11 libraries and an installed font are needed on minimal systems. DEB now declares its detected glibc minimum; DEB/RPM/Arch recipes explicitly include display and font prerequisites. Arch initially exposed Slint's missing-system-font panic, then passed after the font dependency was installed. AppImage dependencies are not fully bundled, so that successful run does not establish portability to older distributions. The next client CI baseline targets older Linux to reduce the glibc minimum.

The Linux screenshots in screenshots/client-installed-linux-deb-*.png are actual framebuffer captures from the installed package and were visually inspected. A missing session desktop-settings D-Bus service produced a warning in the container; rendering and awaited process exit still succeeded. No complete desktop-session integration is inferred. The generic installer CI separately hit an Xvfb display startup race; both smoke invocations now request an automatically selected display with -a.

Flutter packages preserve the app's original NOTICES.Z, GPL license, lockfile, a native dependency SBOM and native notices found for 161 of 165 initial and 174 of 178 final resolved target crates. Four native records and Linux target notices still require distribution review. Corresponding source archives are retained beside the candidates. These packages have not passed production signing or clean-machine Windows runtime checks.


The native installer embeds the unmodified Noto Sans font with its SIL Open Font License and pinned upstream provenance. Actual release software and FemtoVG smoke processes passed with --no-system-fonts; the software snapshot is retained in screenshots/setup-no-system-fonts-software.png. The version-specific fontique API is gated by the exact Slint 1.19.1 pin. Full Rust tests passed (18 standard tests; registry and artifact-dependent tests remain opt-in in the default suite). Both opt-in tests were separately run and passed: actual-client installation/rendering/upgrade/removal, and unique per-user HKCU uninstall registration/removal. This does not claim graphical self-uninstall from an installed copy.

Actual final Android universal APK and AAB outputs from source 1b552e0/engine3a09aec were preserved byte-for-byte, with corresponding source, lockfile, GPL license, ARM64 native dependency SBOM and native notices (179 of 183 records found). Each of the three reported ABIs contains libyasomi_native.so, libflutter.so and libapp.so with matching ELF class/machine. A regression rejects incomplete-engine or wrong-architecture archives before they can be labeled universal. The APK/AAB package checks and asset-inventory SPDX SBOM do not establish signing identity or device behavior; those remain client/runtime release gates. The final client agent is performing Android native integration separately.

Final Flutter Windows package data and every original library/executable were rehashed inside both ZIP and MSIX, including data/app.so. Final package/source references are machine-readable in evidence/central-candidates.json. The file-inventory SPDX document accompanies the actual source-specific dependency SBOMs; it does not replace dependency/license review.


Release-set inspection found that the original Rust and Flutter portable archives had the same basename. The packager now includes the edition in each ZIP name; real archives were regenerated without changing any payload bytes. Regression checks prove those names coexist, and the unsigned update-metadata producer rejects case-insensitive collisions consistently with the Rust verifier. A concrete development set at dist/candidates/verified-development-set-85e51da contains actual packages and unsigned update.json with exact sizes/hashes. There is deliberately no update.sig; no publisher private key was introduced and no release was published.

The first ARM64-only Android candidate (SHA-256 8955cd82e139dfea2a475db931f850f61a2714f9f1b377af069b617879ab26b4) was rejected because it contained partial extra ABI libraries without corresponding Flutter/app libraries. Its bytes were retained for diagnosis; it is excluded from accepted assets. The client repository is correcting Gradle ABI filtering. The preserved universal APK and AAB still pass all three ABI checks. Android SDK apksigner 36 reports the unsigned universal APK does not verify (missing META-INF/MANIFEST.MF); no JAR signing entries exist in APK/AAB. Production signing is a pending gate, not a successful signature check.
