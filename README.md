# Yasomi Installer

Centralized native packaging and distribution for Yasomi Image Search. The custom installer is written in Rust and Slint, with an AMOLED black and purple interface. No WebView, browser scripts, Node.js or administrator elevation is used.

## Current implementation

The installer authenticates an offline Ed25519-signed release manifest before reading it, streams package files into a staging directory, checks size and SHA-256, then activates the verified installation with a directory rename. Rust, Flutter or both editions can be selected. Optional Windows desktop/Start Menu shortcuts and explicitly requested application launch are supported. Existing shortcuts are preserved. Existing installations are detected by a receipt. A failed verification leaves the current installation intact. An upgrade retains the previous installation in a sibling `.<name>-backup` directory. Inspect and manually archive that backup before a subsequent upgrade; the installer deliberately refuses to overwrite it.

Uninstall requires two clicks and removes receipt-listed application files only. Untracked data remains. Client preferences must live in the platform's separate application-data directory, outside the binary installation directory. Untracked files within an old installation remain in its upgrade backup. Package paths cannot traverse directories, use Windows device names, or contain symbolic links/reparse points.

The publisher key must be obtained independently from an authenticated channel. Never trust a key shipped beside a downloaded package. No production trust anchor or signing credentials have been provisioned; no production release is claimed.

## Build and launch

Rust 1.99.1 and the Windows MSVC build tools are used in development. Linux needs a C/C++ toolchain, Fontconfig, XKB, Wayland and OpenGL development libraries. GUI dependencies are pinned to Slint 1.19.1 in Cargo.lock.

```powershell
cargo test --locked --no-default-features
cargo fmt --all --check
cargo clippy --locked --all-targets -- -D warnings
cargo build --locked --release
cargo run --locked --bin yasomi-setup
```

`SLINT_BACKEND=winit-software` selects the software renderer; `winit-femtovg` selects GPU rendering. `yasomi-setup --smoke-test` displays the actual native window and closes after 500 ms. CI executes the software smoke test on Windows and under Xvfb on Linux. CI definitions are not evidence of a successful remote run.

## Prepare packages

Copy tested client build outputs into `payload/rust/` and `payload/flutter/`, including required Flutter DLLs/data. The installer does not execute build artifacts or download arbitrary release assets.

```powershell
cargo run --locked --no-default-features --bin yasomi-package -- payload 0.1.0 windows x86_64 manifest.json
python scripts/bundle.py payload dist/0.1.0/windows/x86_64 --version 0.1.0 --platform windows --arch x86_64
```

The bundle script creates an explicitly unsigned portable ZIP, SHA256SUMS, payload directory, file-inventory SPDX 2.3 SBOM and machine-readable manifest. The file-inventory SBOM does not replace dependency/license analysis: retain the clients' dependency SBOMs as well. Sign the exact `manifest.json` bytes offline with Ed25519 and provide the raw 64-byte signature as `manifest.sig`. Distribute the trusted public key through a separately authenticated channel. Signing keys must never be committed or stored in release payloads. Version `0.1.0` is source metadata, not a published release.

## Release controls

Only this repository may publish final packages. Client workflows should upload intermediate artifacts within their own repositories. A release operator or GitHub App with narrow read permissions must collect the exact successful workflow artifacts and source revisions, then run packaging checks here. Default `GITHUB_TOKEN` permissions do not grant cross-repository access. No cross-repository secret or signing key is assumed.

Run `cargo cyclonedx --all` to create the dependency SBOM. Require successful tests, dependency audit, native build checks, manifest signature verification, checksum verification and signing review before publishing. Unsigned native binaries must be labeled unsigned even if the package manifest is signed. Android APK/AAB files must be installed via Android's standard package manager.

## Remaining work

Windows uninstall registry registration, automatic shortcut cleanup and MSI packaging are not yet implemented. Linux AppImage/DEB/RPM/Arch/Flatpak recipes, Android artifact collection, automated release orchestration, update retrieval and signing provisioning remain pending. The installer does not claim support for installing those unproduced formats. No release is published automatically. The bundle script requires Python 3.12 or later.

Security assumptions: a non-malicious local user controls the chosen destination and independently authenticates the publisher key. The installer is not a privilege boundary against another process running as the same user. It never requires root/administrator. Maximum file size is 2 GiB and manifest size is 4 MiB. Installation ownership receipts are local metadata, not signed proof; only uninstall a destination you trust.

## License and dependencies

Project code is GPL-3.0-or-later. Slint is used under its GPLv3 option for this open-source distribution; preserve its copyright and third-party notices when packaging. See [Slint licensing](https://slint.dev/pricing) and [the Rust integration documentation](https://docs.slint.dev/latest/docs/rust/slint/). Dependency licenses must be included in final packages. Source and corresponding build instructions must accompany GPL distributions.
