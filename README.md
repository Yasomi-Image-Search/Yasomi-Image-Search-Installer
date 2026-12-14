# Yasomi Installer

Centralized native packaging and distribution for Yasomi Image Search. The custom installer is written in Rust and Slint, with an AMOLED black and purple interface. No WebView, browser scripts, Node.js or administrator elevation is used.

## Current implementation

The installer authenticates an offline Ed25519-signed release manifest before reading it, streams package files into a staging directory, checks size and SHA-256, then activates the verified installation with a directory rename. Rust, Flutter or both editions can be selected. Optional Windows desktop/Start Menu shortcuts and explicitly requested application launch are supported. Existing or user-modified shortcuts are preserved; installer-owned, unchanged shortcuts are tracked outside the binary directory and removed on uninstall. Existing installations are detected automatically by a receipt. A failed verification leaves the current installation intact. Upgrades retain previous installations in sibling `.<name>-backup`, `.<name>-backup-1`, etc. directories without overwriting earlier backups. Inspect and archive these deliberately; no user data is pruned automatically.

Uninstall requires two clicks and removes receipt-listed application files only. Untracked data remains. Client preferences must live in the platform's separate application-data directory, outside the binary installation directory. Untracked files within an old installation remain in its upgrade backup. Package paths cannot traverse directories, use Windows device names, or contain symbolic links/reparse points.

Normal release builds discover the bundled package beside the installer and authenticate it using an embedded publisher public key. Configure the public `YASOMI_RELEASE_PUBLIC_KEY` build environment variable to 64 hexadecimal characters before compilation; the build script rejects malformed keys. The normal user flow does not ask users to paste cryptographic metadata. Development builds without a configured publisher key clearly disable normal installation. Advanced offline import exposes package/key controls for independently authenticated test or recovery packages. Never trust a key supplied alongside an unknown download. No production trust anchor or private signing credentials have been provisioned; no production release is claimed.

## Build and launch

Rust 1.99.1 and the Windows MSVC build tools are used in development. Linux needs a C/C++ toolchain, Fontconfig, XKB, Wayland and OpenGL development libraries. GUI dependencies are pinned to Slint 1.19.1 in Cargo.lock.

```powershell
cargo test --locked --no-default-features
cargo fmt --all --check
cargo clippy --locked --all-targets -- -D warnings
cargo build --locked --release
cargo run --locked --bin yasomi-setup
```

`SLINT_BACKEND=winit-software` selects the software renderer; `winit-femtovg` selects GPU rendering. `yasomi-setup --smoke-test --snapshot output.png` renders the actual native window, captures its framebuffer and closes. PNG encoding runs on a worker. `--destination PATH` preselects a directory without installing anything, and `--advanced-import` opens the recovery controls. The layout scrolls on small displays. CI covers both renderers on Windows and X11/Xvfb; Linux's FemtoVG check uses software OpenGL rather than claiming hardware-GPU coverage. CI definitions are not evidence of a successful remote run.

`yasomi-install` is the offline command-line companion for repeatable deployment and testing. Run it without arguments for its usage. `install` requires an authenticated package and explicit edition selection; `--launch` explicitly runs the installed client. `uninstall TARGET --confirm` requires an explicit confirmation argument. The process-level integration test uses these actual executables and a host-compiled test client in an isolated temporary directory; it is not a claim that every graphical client workflow was exercised.

## Prepare packages

Copy tested client build outputs into `payload/rust/` and `payload/flutter/`, including required Flutter DLLs/data. Package construction does not execute collected binaries; separate hosted lifecycle gates explicitly launch the owned clients. The installer never silently executes arbitrary release assets.

For Windows Add/Remove Programs support, include the tested installer as `yasomi-setup.exe` inside each selected edition directory before creating and signing the manifest. Only a manifest-owned installer is registered under HKCU; no elevation is requested. `yasomi-setup --uninstall INSTALL_DIRECTORY` opens the normal two-click confirmation flow. When launched from the installation itself, it first copies itself to a unique temporary executable so Windows can remove the installed executable. A hidden cleanup process removes that temporary copy after it exits. Registry entries are removed after successful uninstall. Shortcut cleanup checks the recorded destination, SHA-256 and COM target before removal, preserving pre-existing/user-modified links.

```powershell
cargo run --locked --no-default-features --bin yasomi-package -- payload 0.1.0 windows x86_64 manifest.json
python scripts/bundle.py payload dist/0.1.0/windows/x86_64 --version 0.1.0 --platform windows --arch x86_64
```

The bundle script creates an explicitly unsigned portable ZIP, SHA256SUMS, payload directory, file-inventory SPDX 2.3 SBOM and machine-readable manifest. The file-inventory SBOM does not replace dependency/license analysis: retain the clients' dependency SBOMs as well. Sign the exact `manifest.json` bytes offline with Ed25519 and provide the raw 64-byte signature as `manifest.sig`. Distribute the trusted public key through a separately authenticated channel. Signing keys must never be committed or stored in release payloads. Version `0.1.0` is source metadata, not a published release.

## Release controls

Only this repository may publish final packages. Client workflows upload intermediate artifacts within their own repositories. Central hosted workflows collect exact successful artifacts and source revisions, then run packaging checks here. Read-only access to these public client artifacts has been verified with the scoped Actions `github.token`; this does not imply cross-repository write permission. No human OAuth credential or signing key is copied into CI.

The manual `Collect verified client artifacts` workflow downloads artifacts only from the three authorized client repositories. Public collection uses the scoped Actions token; an optional `YASOMI_ARTIFACT_READ_TOKEN` must be narrowly scoped if private-artifact access is later required. The collector rejects incomplete/failed runs, mismatched revisions and pull-request-triggered builds; records source provenance; and never executes artifacts. Native Rust artifacts are named `native-desktop-Windows` and `native-desktop-Linux`. Collection is a preparation step, not a production release.

The `Prepare verified package candidates` workflow combines collection with Windows portable/MSIX, five Linux formats or Android inventory and actual lifecycle checks. An explicit full `engine_commit` is required and must match the source-bound client lock; curated dependency floors remain mandatory. Flutter intermediate artifact names are `desktop-flutter-Windows-unsigned-intermediate`, `desktop-flutter-Linux-unsigned-intermediate` and `android-flutter-unsigned-intermediate`. The workflow uploads candidates here and has no permission to publish a release. Successful checkpoints, exact source correspondence and signing distinctions are recorded in [hosted evidence](docs/HOSTED-VERIFICATION.md); older checkpoints do not qualify a newer source.

## Linux and Android packaging

```sh
python scripts/linux_packages.py LINUX_CLIENT_BUNDLE dist/linux-rust --edition rust --version 0.1.0 --arch x86_64 --deb --rpm
python scripts/android_artifacts.py ANDROID_CI_OUTPUT dist/android --version 0.1.0
```

Linux input is the actual Rust executable directory or complete Flutter Linux bundle. Windows executables and wrong ELF architectures are rejected. The script creates a standard root filesystem, desktop integration/icon, Debian control metadata, RPM spec, Arch `PKGBUILD`, Flatpak manifest and AppDir; optional flags invoke installed `dpkg-deb`, `rpmbuild`, `makepkg`, `appimagetool` and Flatpak finish/export/bundle tools to produce the real formats. No tools are downloaded implicitly. AppDir dependencies must be bundled/reviewed before claiming AppImage portability. Flatpak uses Freedesktop 26.08 and minimal network/display/Secret Service permissions; prebuilt binaries must be compatible with that runtime. Target-distribution shared-library resolution, sandbox browser/download integrations and installation behavior still require runner validation.

The recipes follow the official [Debian format](https://www.debian.org/doc/debian-policy/ch-binary.html), [AppDir specification](https://docs.appimage.org/reference/appdir.html) and [Flatpak builder documentation](https://docs.flatpak.org/en/latest/first-build.html). Recipe generation with ELF fixtures is not evidence that Linux packages have launched.

Android inventory preserves exact APK/AAB bytes, validates archive paths/manifests and the Rust library's presence, records detected ABIs, and generates checksums, an asset-inventory SPDX SBOM and release metadata. Only builds containing all standard Flutter ABIs are labeled universal. Signing status is explicitly **unverified** until Android signing tooling and the expected certificate fingerprint are checked. The inventory is not a dependency SBOM. APKs must use the Android system package installer; AABs are distribution inputs, not directly installable APKs.

## Standard Windows packages

`scripts/windows_msix.py` prepares an actual Windows bundle for MSIX and invokes an independently installed Windows SDK `MakeAppx.exe` when `--makeappx` is supplied. The builder validates PE architecture, package paths, version/publisher fields and secret-file exclusions. It never creates or installs a signing certificate, and it refuses to overwrite an existing package. MakeAppx semantic validation remains enabled. See [verification evidence](docs/VERIFICATION.md) for the produced unsigned candidates. An unsigned MSIX is not a trusted installable release; signing and runtime prerequisites remain required.

`Prepare verified installer bootstrap` collects the four unchanged tools from an exact successful Installer run and produces an unsigned ZIP and MSIX with selected dependency texts, SBOM, source provenance and hashes. [Hosted bootstrap evidence](docs/HOSTED-VERIFICATION.md#installer-bootstrap-archive-and-msix) includes actual extracted GUI startup and a separate ephemeral test-signed MSIX copy's OS installation/removal. These development tools contain no client payload, and production trust is unconfigured.

## Signed update checks

The optional `updates` feature provides a manual, bounded update checker for this repository's GitHub Releases. It verifies exact Ed25519-signed `update.json` bytes against a separately provisioned publisher key, selects semantic stable/prerelease channels, prevents downgrades and validates protocol/platform/asset URLs. It never executes a release asset. `yasomi-update verify RELEASE_DIRECTORY TRUSTED_PUBLIC_KEY` additionally verifies every package's SHA-256 and length before release or installation. See [the update contract](docs/UPDATES.md) for reuse by native clients without Slint tooling.

Run `cargo cyclonedx --all` to create the dependency SBOM. Require successful tests, dependency audit, native build checks, manifest signature verification, checksum verification and signing review before publishing. Unsigned native binaries must be labeled unsigned even if the package manifest is signed. Android APK/AAB files must be installed via Android's standard package manager.

`python scripts/license_inventory.py NEW_OUTPUT_DIRECTORY` preserves packaged dependency license/notice files and writes an inventory marking missing notices for manual review. `--manifest-path` and `--target` select an exact client source snapshot and its resolved target graph. Paths outside a crate source directory are rejected. Keep this inventory with the dependency SBOM and resolve notices for the dependencies actually included in each shipped target. The CI signature scan supplements GitHub secret scanning; it recognizes common private-key/GitHub/AWS credential signatures and does not claim complete secret detection. Package builders reject known signing-key and credential filenames.

## Verified development checks

Current hosted package gates and actual lifecycle results are recorded in [docs/HOSTED-VERIFICATION.md](docs/HOSTED-VERIFICATION.md). Historical local commands, screenshots and candidate hashes remain in [docs/VERIFICATION.md](docs/VERIFICATION.md). Hosted checks cover native installation/security, signed updates, shortcuts, graphical self-uninstall, both rendering backends, package structure and dependency auditing. Each run's status and exact source metadata determine which checks passed; old candidates are retained as historical evidence.

The first RustSec audit identified [RUSTSEC-2026-0620](https://rustsec.org/advisories/RUSTSEC-2026-0620.html) in Curve25519 4.1.3. Updating Ed25519 to 3.0.0 resolved Curve25519 to patched 5.1.0; the repeated audit reports zero vulnerabilities. Seven upstream maintenance warnings remain (`bincode`, `chrono`, `pin-utils`, `ttf-parser`, `zbus_names`, `zvariant`, `zvariant_derive`), primarily in the GUI's cross-platform dependency graph. These warnings have not been hidden. Audit results describe the current database snapshot, not a guarantee of security.

Historical local `dist/compliance/` evidence covered496 of551 all-platform resolved records. Current hosted inventory preserves source identities and full original texts, checks the selected normal/build release tree separately, and leaves optional/nonselected gaps explicit. The Installer bootstrap's selected Windows graph passed322 records with no selected gaps. Recorded hosted client checkpoints also passed native self-uninstall, shortcut ownership and standard-user lifecycle; they do not establish an arbitrary fresh machine's runtime prerequisites or qualify later client sources. Production signing/publication remain unconfigured.

## Remaining work

MSI packaging remains pending; MSIX and portable candidate generation are implemented. Hosted Rust and Flutter Linux DEB/RPM/Arch/AppImage/Flatpak lifecycle runs have passed for their recorded sources. Runtime requirements, including the glibc floor, are derived from actual bundled executables and libraries; successful modern-distribution startup does not establish older-distribution portability. Android inventory requires complete matching ELF libraries in every reported ABI and records APK/AAB signing state. Current-source candidates must pass the fresh source-lock security gates. Production publication, publisher/signing provisioning and a live signed update release remain pending. Manual update transport and cryptographic verification are implemented; no successful signed production update is claimed. No release is published automatically. Packaging scripts require Python 3.12 or later.

Security assumptions: a non-malicious local user controls the chosen destination and independently authenticates the publisher key. The installer is not a privilege boundary against another process running as the same user. It never requires root/administrator. Maximum file size is 2 GiB and manifest size is 4 MiB. Installation ownership receipts are local metadata, not signed proof; only uninstall a destination you trust.

## License and dependencies

Project code is GPL-3.0-or-later. Slint is used under its GPLv3 option for this open-source distribution; preserve its copyright and third-party notices when packaging. See [Slint licensing](https://slint.dev/pricing) and [the Rust integration documentation](https://docs.slint.dev/latest/docs/rust/slint/). Dependency licenses must be included in final packages. Source and corresponding build instructions must accompany GPL distributions.

The native installer embeds Noto Sans under the SIL Open Font License (assets/fonts/OFL.txt). Its pinned Slint 1.19.1 fontique API supplies the generic sans-serif fallback. `--no-system-fonts --smoke-test --snapshot output.png` verifies rendering without host fonts. Font provenance and its original license accompany corresponding source and installer archives.

Portable ZIP asset names include the selected edition (`yasomi-rust-...`, `yasomi-flutter-...` or `yasomi-desktop-both-...`) so different clients can coexist in one centralized GitHub Release. Update metadata preparation also rejects case-insensitive filename collisions before signing.
