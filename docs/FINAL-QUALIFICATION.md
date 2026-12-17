# Final hosted qualification inputs

No final client package or paired comparison has been dispatched. Historical passing checkpoints do not fill the pending producer fields in [the input matrix](evidence/final-package-inputs.json).

The engine input is `a22a441418cd8b27371f9e2d1c976ee7eb963c04`. Each final producer must be a complete successful trusted push/manual run at its exact source SHA, with that engine pinned in its source lock. Serde/core/derive230, serde_json157 and pin-project-lite19 minimums remain required. Do not select a PR synthetic merge run or a partially green producer. Version fields must be checked against the selected client source; they are not invented release announcements.

| Producer | Required central target jobs | Intermediate artifact |
| --- | --- | --- |
| Native desktop `b816a85aab4b32b88e4aa7bedc1a8adaead89fd1`, version 0.1.0, green producer [49866311775](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Desktop-Rust/actions/runs/49866311775), final source review pending | Windows x64, Linux x64 | `native-desktop-Windows` (17032842429), `native-desktop-Linux` (17032473091) |
| Flutter desktop, pending final stable source/run | Windows x64, Linux x64 | `desktop-flutter-Windows-unsigned-intermediate`, `desktop-flutter-Linux-unsigned-intermediate` |
| Flutter Android, pending final stable source/run | Android, architecture input `aarch64` (actual ABIs independently inspected) | `android-flutter-unsigned-intermediate` |

Set `INSTALLER_REF` to the Installer branch or tag whose tip matches the reviewed, fully green workflow commit. Fill the other variables from the exact qualified source and target rows. These commands dispatch hosted Actions.

```powershell
$Engine='a22a441418cd8b27371f9e2d1c976ee7eb963c04'
# Fill from the reviewed successful producer matrix, then run once per target row.
gh workflow run package.yml --repo Yasomi-Image-Search/Yasomi-Image-Search-Installer --ref $INSTALLER_REF -f edition=$EDITION -f platform=$PLATFORM -f architecture=$ARCH -f version=$VERSION -f run_id=$PRODUCER_RUN -f commit=$SOURCE_SHA -f artifact=$ARTIFACT -f engine_commit=$Engine
```

Each Windows job recollects the exact client source, freshly audits its actual lock, and checks its selected normal/build dependency notice graph and SBOM. The separately embedded Installer GUI has its own current default-feature selected graph, full texts, SBOM, manifest/lock equality and setup hash provenance. Its normal GUI Install/upgrade/progress/failure/uninstall route runs against the actual qualified payload through `actions_windows_normal_gui.ps1 -ClientBundle collected/bundle -ClientEdition ... -ClientOrigin collected/origin.json`. It uses runner-only temporary signing/public-anchor copies and restores the original unset-trust installer by hash. Test upgrade manifests use QA versions0.1/0.2 around the same exact payload; they do not claim a new client binary version. Fixture success alone does not qualify this real-client route. Existing real-client startup, standard-user, shortcuts, graphical self-uninstall and copied MSIX OS gates also remain required.

Each Linux producer dispatch must finish all five downstream DEB/RPM/Arch/AppImage/Flatpak jobs and their real lifecycle gates. Each Android dispatch must recollect the same producer's selected Maven/runtime inventory, bind every package/source hash, preserve applicable full notice bodies and schema-valid SBOM, validate all reported APK/AAB ABIs and cryptographic signing state, then run the exact-release test-copy OS install/restart/upgrade/uninstall gate. x86_64 emulator success is distinct from ARM static validation and direct AAB installation is not claimed. No ephemeral key or test-signed copy is uploaded.

After both final desktop Windows producers and source locks qualify, dispatch the single-runner comparison with those same exact sources/runs:

```powershell
gh workflow run compare-releases.yml --repo Yasomi-Image-Search/Yasomi-Image-Search-Installer --ref $INSTALLER_REF -f rust_run=$RUST_RUN -f rust_commit=$RUST_SHA -f flutter_run=$FLUTTER_RUN -f flutter_commit=$FLUTTER_SHA -f engine_commit=$Engine
```

After both central Windows package runs succeed, dispatch the combined setup candidate. Use the same qualified client SHAs and the Installer SHA used by both package runs:

```powershell
gh workflow run combined-windows.yml --repo Yasomi-Image-Search/Yasomi-Image-Search-Installer --ref $INSTALLER_REF -f rust_run=$RUST_WINDOWS_PACKAGE_RUN -f rust_commit=$RUST_SHA -f flutter_run=$FLUTTER_WINDOWS_PACKAGE_RUN -f flutter_commit=$FLUTTER_SHA -f installer_commit=$PACKAGE_INSTALLER_SHA -f engine_commit=$Engine -f version=$VERSION
```

The combined artifact contains the portable archive, both payload directories, an unsigned setup and manifest, notice inventories, corresponding source archives, and checksums. The hosted normal setup test selects both actual apps and verifies the installed bytes after install and upgrade. The package still needs a publisher-trusted setup build and a signed manifest for distribution.

Require schema2, workload `yasomi-openverse-moon-full-v1`, common normalized-response-ready and encoded-thumbnail-byte arrival definitions, and the complete controller workflow. Retain every original attempt/failure, capture waits, renderer and sampling/clock definitions. Do not compare legacy decoded-thumbnail and byte-arrival fields, adjust unequal capture waits into a speed claim, or infer GPU/energy/first-paint measurements. There is no automatic production publication or signing assumption.

The independent normal GUI test with inert fixtures passed at source `a8758f37314093fa63c199c5d29fa5eff1207cee`. Progress reached 1 on install and upgrade. The GUI rejected a bad signature at 0, payload corruption at 0.9, and a locked activation after staging reached 1. It preserved the installed version and inventory through each failure and completed two-click uninstall. Seed removal and restoration to original SHA `d1fd6f8c7d353b2c0b2f75667ca8add62dcbbacf8abbbbb8b64c1d2294471f88` passed. An opaque region obscures the bottom update controls in the PrintWindow captures. [Fixture run 49865875591](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/49865875591)

The label correction at `5344695e0a66a48cb747861950eacec2573e2ce3` passed the same lifecycle. The GUI reported 0.1.0 after install, 0.2.0 after upgrade and each failed install, and no installation after uninstall. Every case recorded that Detect version was never invoked. The ephemeral seed was removed, and the original and restored setup hashes both equal `c9636873aae67c23d6ac407dbf63cfa6f40f76394e006d63d9d2155ceaa32fd6`. Attempt 1 passed both native jobs and audit. The pinned Gitleaks download returned HTTP 504, then the isolated attempt 2 retry passed. [Hosted run and GUI evidence](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/49928223273)
## Physical Android ARM64 smoke

`android-arm-physical.yml` downloads an exact successful central Android candidate and checks the GitHub artifact digest, candidate manifest, ARM64-only ABI and release package identity. It makes a temporary test-signed copy and verifies that the APK payload members still match the original. The default dispatch stops after preparation and uploads the evidence. The test signing key and APK copy are temporary.

To enable physical runs, provision an AWS Device Farm project in `us-west-2` and assign one physical ARM Android device. Set `YASOMI_DEVICE_FARM_PROJECT_ARN`, `YASOMI_DEVICE_FARM_DEVICE_ARN` and `YASOMI_DEVICE_FARM_ROLE_ARN` as repository Actions variables. Configure the AWS role to federate with GitHub Actions for `Yasomi-Image-Search/Yasomi-Image-Search-Installer` on `main`, scoped to the Device Farm project and the operations used by the workflow. [GitHub federation in AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws) · [Device Farm access management](https://docs.aws.amazon.com/devicefarm/latest/developerguide/security-iam.html)

Dispatch from `main` with `physical=true` after confirming the project's device-minute allowance. The test submits one five-minute device job and records the run, device and outcome. AWS re-signs APKs on public devices. A passing run establishes physical ARM64 launch and built-in UI smoke coverage. The separate emulator run covers the controlled upgrade and uninstall sequence. [AWS run options](https://docs.aws.amazon.com/cli/latest/reference/devicefarm/schedule-run.html)
