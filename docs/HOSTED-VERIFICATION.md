# Hosted package verification

Installer main `41847733854b3f1d6f2dabd0c4ca7da84da1d6cd` passed the full hosted [48145552386](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48145552386): Windows/Linux formatting, headless installation core, default tests, lint, releases, software/FemtoVG rendering, audit and secret scanning. The Windows job also passed the actual non-administrator account lifecycle. All execution runs on GitHub Actions; no production release has been published.

The core checks that the original receipt is unchanged after staging and before activation. Deterministic regressions preserve a newly created unowned target and respect an installation removed during copying. Both-edition install/uninstall and shared preference preservation are separately covered. These operation tests use explicitly labeled inert fixtures; real-client startup and graphical self-uninstall have separate evidence below.

## Source and security qualification

`package.yml` requires an exact successful trusted push/manual client run, full source SHA and artifact name. A PR merge artifact is rejected. Public cross-repository reads work with the scoped Actions token; no human OAuth token or extra secret is needed for these public repositories.

The workflow retains corresponding client/Installer source archives and producer metadata. It safely extracts the actual client source, requires serde_json >=1.0.157 and pin-project-lite >=0.2.19 in its Cargo.lock, then runs a fresh cargo-audit against that lock. Source-specific CycloneDX/native notices and actual asset SHA-256/SPDX inventories accompany candidates. Older successful CI runs do not bypass current source-lock gates. The reviewed Installer lock refresh passed [48063146007](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48063146007).

Final application qualification additionally awaits the clients' confirmed import/export schema remediation and remaining changes. A passing historical audit does not establish that later application-level fixes are present.

## Verified package checkpoints

These are unsigned development qualification checkpoints. They do not prove later client features or replace final current-source package gates.

| Exact checkpoint | Actual hosted result |
| --- | --- |
| Rust `40226c85915448ee24e669e32750251e824f870c`, producer `48066314791` | [48127849998](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48127849998): all five DEB/RPM/Arch/AppImage/Flatpak lifecycle jobs passed. |
| Flutter `fc54636620d383dfebdcfbb9171ddb50796c95a3`, trusted push `48066029999` | [48127858797](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48127858797): all five Linux formats passed actual installed-client startup/lifecycle checks. |
| Same Flutter `fc54636` source, Installer `a04710a` | [48140626394](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48140626394): real full-bundle install/launch/upgrade, shortcuts/HKCU, actual standard-user operations, two-click UIA graphical self-uninstall, and ephemeral test-signed MSIX OS install/remove passed. |
| Strict-schema Rust `aa5d16f2a0cd7c6340f77e5a8e3134eef89ae899`, trusted manual producer `48303992386`, Installer `4184773` | Windows [48306839793](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48306839793) and all five Linux formats in [48306845771](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48306845771) passed. This includes the post-staging receipt guard, real client lifecycle/shortcuts/UIA self-uninstall and test-only MSIX OS lifecycle. Later `ad66139` client changes are not covered by this checkpoint. |

The seven strict-schema native package hashes, exact producer/source references and retry history are in [native-aa5d16f-qualification.json](evidence/native-aa5d16f-qualification.json). Linux attempt1's DEB prerequisites stopped on Ubuntu archive404s for libheif before app installation; only that failed job was retried. Attempt2 passed while retaining the four earlier successful format jobs. This infrastructure retry is not presented as a clean first attempt.

The ten Linux package hashes, producer references and fresh audits are recorded in [hosted-linux-qualification.json](evidence/hosted-linux-qualification.json). Both client locks reported zero vulnerabilities; recorded maintenance warnings remain visible. DEB upgrade/removal preserves untracked data, RPM explicitly verifies unsigned-package digests, Arch builds unprivileged, AppImage verifies official tooling digests and tests extract/run, and Flatpak tests offline sandboxed launch/removal with its declared runtime. Successful modern-distribution startup does not establish older-distribution portability; glibc requirements come from all shipped ELF files.

The standard-user helper creates an ephemeral Users-only account and asserts its actual token is not Administrator. It uses that account's profile for signed installation, shortcuts, HKCU registration, uninstall and preference preservation, then removes only its own account/fixtures. This does not claim GUI/session startup in the new user's desktop. Hidden Flutter startup may have no MainWindowHandle; the bounded application smoke verifies real engine initialization, first frame and exit instead.

MSIX candidates remain unsigned. Only an independently copied test package is signed using an ephemeral runner key-store certificate and installed/removed; no private key is exported. Android checks record APK/AAB signature state and match a publisher only when the expected public fingerprint is configured. No production signing identity is inferred.

Android candidate preparation now retains the generated native notices/SBOMs instead of leaving them in the intermediate collection directory. It derives Rust targets from every ABI actually verified in the APK/AAB archives, captures each target's normal/build tree and publishes a separately hashed `android-notices.zip` compliance asset with source provenance and root license. APK/AAB bytes are unchanged. Metadata fixtures cover all four supported ABI mappings; execution with the final mobile producer remains a separate qualification gate.

That metadata follow-up, source `56e549ed5d258e05d5e536cd6121fdf38d72dd33`, passed all Windows/Linux/native/audit/secrets checks in [48368153775](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48368153775) and was integrated into main by a normal fast-forward. Actual final Android release qualification remains pending its successful producer run.

## Exact license notices and graph scope

The source-only [48302581187](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48302581187) reviewed Rust `fe7895755dd92ac9c467007f450b4f88509870bd` and Flutter `5c61f06cf6402d48262fa048a3d6b2886719a69d` with Installer4184773:

| Source | Windows crate-level texts | Linux crate-level texts |
| --- | --- | --- |
| Rust `fe78957` | 416/416 | 541/544; three unresolved optional records below |
| Flutter `5c61f06` | 178/178 | 229/229 |

All records in the reviewed selected normal/build release dependency trees have corresponding notices. The broader Cargo metadata inventory includes resolved build/test/runtime and optional packages; it does not assert every package is linked into a shipped executable. The three unresolved optional Linux records are drm-fourcc2.2.0, libseat0.2.4 and libseat-sys0.2.0. Their pinned trees contain no full license file, and they are absent from those selected release trees. No generic license template replaces them. skia-bindings preserves its packaged dirty-VCS flag; its upstream license is not an assertion that its entire published source exactly matches that clean Git tree.

Original and nested notices are retained, including the independent Dart SDK BSD notice. Supplements contain complete author-provided texts at the registry package's recorded Git revision. [The manifest](../assets/dependency-notices/manifest.json) binds exact package name/version/repository/VCS identity to each original file's SHA-256 and source URL/archive path. Mismatched revisions skip a supplement; altered text fails checksum verification. A nested SDK notice alone does not resolve a missing parent license. Git attributes preserve original bytes on Windows and Linux.

Root GPL, engine and Slint texts, full Flutter bundle NOTICES.Z, and font OFL/provenance remain preserved with corresponding source. Earlier reviews [48128442891](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48128442891), [48130272397](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48130272397) and [48140043036](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48140043036) retain the original gaps and exact packaged VCS evidence. Historical Flutterfc lacked its own native crate metadata/body; Flutter5c's explicit GPL/native LICENSE closes that source-specific gap. This inventory does not by itself approve production distribution.

## Preserved earlier attempts

| Hosted run | Recorded outcome and correction |
| --- | --- |
| [47864160732](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/47864160732) | Flutter startup passed; graphical self-uninstall's immediate enabled-button lookup failed. Polling the exact owned root/button passed later in48140626394. |
| [48065368028](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48065368028) | Standard-user helper failed before account creation because Windows PowerShell inherited incompatible PowerShell7 module paths. Explicit system module paths fixed it. |
| [48066898209](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48066898209) | Credential logon created a fresh environment; the child guard rejected missing GITHUB_ACTIONS. The parent now forwards only that public flag and preserves its process handle/exit status. |
| [48128443767](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48128443767) | Signed install under the real non-administrator token passed, then the fixture's unsupported shortcut name was rejected. Production edition names fixed the fixture. Complete lifecycle passed48130273237 and subsequent native runs. |
| [48127361820](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48127361820) | Collector correctly rejected the Flutter PR run. Trusted push48066029999 supplied the accepted fc checkpoint. |
| [48127353620](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48127353620) | Superseded Rust package attempt was canceled before format jobs to add full embedded font OFL/provenance. Replacement48127849998 passed. |

Older successful Rust Windows47517166405, Rust Linux47517806528, Flutter Linux47865517811 and Android47516541312 remain historical format/ABI proofs. Their older source locks are not current release candidates. [Historical local evidence](VERIFICATION.md) is retained separately.

## Matched release comparison

`compare-releases.yml` is registered on main and awaits stabilized, fully green client revisions. No matched current-source comparison has run. It collects exact trusted releases, requires identical engine revisions and runs both pinned wrappers on one Windows VM: Openverse moon/safe search/20 results, thumbnail/viewer/favorite/collection/permitted download/backup restore/history operations. Original outcomes and Actions run/attempt numbers are retained even on failure; there are no automatic retries. Artifacts are unique per run and attempt.

Rust uses its stated software renderer; Flutter uses the default Windows renderer and includes three 350 ms screenshot settle waits. Elapsed time includes those waits and variable public-network latency. CPU/working set are sampled; startup-to-visible-paint, GPU memory and energy are unavailable. A failed attempt remains failed even if a later separate attempt succeeds. No speed ratio is inferred from differing capture overhead or one sequential run.

Final current-source packages and this comparison remain deferred until the remaining client changes stabilize. Source/run/hash artifacts are authoritative; older successful checkpoints cannot stand in for later features.

## Android release signing and OS proof

Mobile producer `2b26ef4e45705ac3899c2e2d3b64598235eeed0b`, successful run48561124608, supplies four release APKs and one AAB. Central inspection in [48635713460](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48635713460) found no APK/JAR signatures or public certificate fingerprints: these originals are unsigned. The producer's emulator integration targets are Debug APKs; their success does not establish that the exact release APKs launch.

The separate hosted `android-release-qa.yml` functional checkpoint gate retains the original bytes and uses temporary, payload-identical aligned copies signed by an ephemeral one-day test key. It checks non-debuggable identity, standard OS universal installation, foreground native-catalog startup, saved-preference restart, matching device-ABI split upgrade with data preservation, and uninstall. Key material and signed copies are never uploaded. APK/AAB cryptographic evidence describes originals separately from test-copy certificate hashes. ARM runtime and direct AAB installation are not claimed on the x86_64 emulator. The same gate is required after curated Android candidate production in `package.yml`.

The first attempt installed the universal copy but failed its UI/native-catalog assertion behind a recorded Pixel Launcher ANR. Its exact XML/logcat and unchanged-original hashes are preserved. Recovery may close only that positively identified unrelated launcher dialog; a Yasomi ANR/crash is never dismissed or counted as success. Complete functional lifecycle [48637017317](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48637017317), Installer360acba, subsequently passed universal install/startup/restart, x86_64 split upgrade/preserved preference and uninstall. [Its original JSON evidence](evidence/android-2b26ef4-release-lifecycle.json) retains exact source/test-copy hashes and ephemeral public certificate fingerprints. Actual upgraded Home and Settings screenshots were inspected. This older229 source is a functional checkpoint, not a final curated package.

Additional foreground assertion run48637652693 found the real native catalog but failed because Android35's `dumpsys window windows` subsection omits the display focus summary. The check now reads the complete `dumpsys window` output and still requires the expected focused app plus catalog and live process. Strengthened [48638393938](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48638393938) passed: `mCurrentFocus` and `mFocusedApp` both identify Yasomi's MainActivity after universal installation, restart and host-split upgrade. This fixture failure is preserved separately from the two complete functional passes.

## Curated dependency policy

Final source qualification requires serde/serde_core/serde_derive1.0.230 or newer, serde_json1.0.157 or newer, and pin-project-lite0.2.19 or newer. The Serde229 withdrawal concerns MSRV metadata and is not described as a new vulnerability. Earlier functional checkpoints remain evidence for their exact sources, independently of this final policy.

Hosted resolver [48637010515](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48637010515) generated the Installer's three-package-only229→230 update and passed `cargo metadata --locked`. The initial strict guard correctly rejected an unrelated bindgen0.73.2 dependency-edge change. The correction retains exactly the existing non-Serde graph; restoration is restricted to that identified baseline edge and all other unexpected resolver changes fail. Full Windows/Linux/native/audit/secrets checks passed [48638396207](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48638396207); exact sourcec7f55c816e74abe665325cea7170d1152816ce0a was normally fast-forwarded into main.

Package and comparison preflight share this dependency-floor validator. A comparison additionally requires both wrapper metric schemas2, exact workload ID `yasomi-openverse-moon-full-v1`, application schemas2 and explicitly defined nonnegative finite response-ready and encoded-thumbnail-byte arrival measurements. Raw legacy thumbnail metrics remain available but are excluded from common measurement points. Each wrapper's own sampling/clock definitions and unavailable window timing are retained; no ratio or first-paint claim is inferred.

Final candidate preparation also checks every selected normal/build dependency against its exact notice inventory identity. Registry packages require the resolved registry source; Git packages require the same URL/query and full commit matching the tree's abbreviated commit; local packages require the exact manifest directory. Ambiguous identities, absent inventory records and selected records without a full crate-level notice fail. `selected-release-notices.json` records target, package IDs, full source/VCS identities and remaining optional nonselected gaps separately. Each record identifies its notice directory and original text hashes; duplicate name/version packages from distinct sources receive separate identity-derived directories so texts cannot overwrite each other. Normal/build/default-feature scope follows the actual native release recipes; it does not assert runtime linkage of the entire graph. Flutter Cargokit release configuration adds only `--locked`, with dependency feature choices in the exact manifest. Existing notice text bytes remain unchanged. The source-only license workflow now requires explicit current full source SHAs rather than defaulting to old historical checkpoints.
