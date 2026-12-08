# Hosted package verification

All builds, dependency resolution, formatting, package execution and application tests now run on GitHub Actions. Local historical candidates below are retained for diagnosis and are not current release candidates. Nothing in these workflows publishes a production release.

## Source and security gates

`package.yml` accepts an exact successful trusted client run, full source SHA and artifact name. Public cross-repository artifact reads were verified with the scoped Actions token; no human OAuth token or additional secret is required for these public repositories. The collector retains the exact corresponding source archive and original run metadata.

Before packaging, the workflow safely extracts that source, checks its actual Cargo.lock for serde_json >=1.0.157 and pin-project-lite >=0.2.19, then runs a fresh cargo-audit against that lock. It generates source-specific native dependency notices and a CycloneDX SBOM. The package inventory additionally records actual file sizes and SHA-256 values in an SPDX document. Passing an older functional run does not override these current security gates.

The Installer lock received both reviewed patches through hosted dependency resolution. The lock-refresh run [48063146007](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48063146007) passed. Client and Installer source archives accompany candidates; license records that require manual review remain a distribution gate.

## Historical hosted lifecycle evidence

These runs prove the listed operations for their recorded sources. Their client lockfiles predate the current security minimums, so they are not final distribution candidates.

| Hosted run | Actual result |
| --- | --- |
| [Rust Windows 47517166405](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/47517166405) | Passed signed fixture installation of the collected real client, launch, upgrade, checksum tamper rejection, shortcuts/HKCU, and native UIA two-click graphical self-uninstall. MakeAppx and an independently copied MSIX passed ephemeral test signing, OS installation and removal. |
| [Rust Linux 47517806528](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/47517806528) | All five DEB, RPM, Arch, AppImage and Flatpak lifecycle jobs passed. DEB upgrade/removal preserved untracked preferences; RPM digest verification explicitly used unsigned-package policy. |
| [Flutter Linux 47865517811](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/47865517811) | All five formats passed actual installed-client startup. Flutter uses its engine/first-frame smoke mode, including process exit status; AppImage launch verification accepts only the launcher or its own descendant window. |
| [Android 47516541312](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/47516541312) | Passed strict package/ABI inventory and APK signing-state inspection. This does not establish a production signing identity. Current workflow additionally inspects AAB JAR signatures and certificate fingerprints. |

Flutter Windows run [47864160732](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/47864160732) failed the graphical self-uninstall UIA control availability check. Its real-client first-frame smoke passed. The helper now polls the enabled uninstall button on the exact owned process root for up to 15 seconds; a current-source successful rerun is still required. Hidden Flutter startup may have no MainWindowHandle; the bounded application smoke verifies actual engine initialization, first frame and successful exit instead.

An independent hosted Windows check creates a disposable local Users-only account and asserts its actual token is not Administrator. It exercises authenticated installation, per-user shortcuts/HKCU registration, uninstall and preference preservation under that account. The basic CI fixture deliberately uses inert installer executables as payload; the package job repeats the check with the collected client. Its first attempt in run [48065368028](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48065368028) failed before account creation because Windows PowerShell inherited incompatible PowerShell 7 module paths. The helper now selects the Windows PowerShell system module directories explicitly; a passing rerun is still required. No new-account application GUI/session behavior is inferred from this operations test.

MSIX distribution candidates remain unsigned. Only a copied test package is signed using an ephemeral runner key-store certificate, installed and removed; the private key is never exported. Android publisher certificate matching is enabled only when the expected public fingerprint is configured. Unsigned or untrusted results are recorded explicitly.

Standard-user attempt [48066898209](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48066898209) passed module loading and created the account, then stopped at the child's hosted-only guard: credential logon supplied a fresh environment without GITHUB_ACTIONS. The parent now forwards that public flag explicitly and caches the child process handle before waiting for its exit code. This preserves the hosted guard and non-administrator assertion. A passing rerun is still required; the same run's Linux native/rendering, audit and secret jobs passed.

Attempt [48128443767](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48128443767) reached authenticated installation under the real non-administrator token, then correctly rejected the fixture's unsupported shortcut display name. The fixture now uses the production Rust/Flutter shortcut names. Its exit code 101 was captured correctly; standard-user shortcut/uninstall completion still needs a successful rerun.

Security-patched Linux pipeline qualification passed all five format lifecycles for Rust source 40226c8 in [48127849998](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48127849998) and Flutter source fc54636/trusted push run48066029999 in [48127858797](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48127858797). Exact ten package hashes, source/run references and fresh audits are recorded in [hosted-linux-qualification.json](evidence/hosted-linux-qualification.json). Both locks had zero reported vulnerabilities; maintenance warnings and unresolved license records remain explicit. These checkpoints do not cover newer client features.

The source-only [notice review 48128442891](https://github.com/Yasomi-Image-Search/Yasomi-Image-Search-Installer/actions/runs/48128442891) retained full discovered license texts. Rust had 17 Windows/21 Linux records without packaged notices; Flutter native had four on each target. Its own native GPL metadata and dependency upstream texts are being reconciled. The review now also preserves packaged VCS revisions/repository URLs and normal/build release dependency trees, so supplementary notices can be matched to exact versions rather than current upstream branches. Complete Flutter bundle notices and source archives are preserved; their presence does not imply these native gaps have been resolved.

## Matched release comparison

`compare-releases.yml` collects two exact successful client releases on one Windows runner and requires identical engine revisions. Each client runs its full Openverse moon/safe-search/20-result workflow, thumbnail/viewer/favorite/collection/permitted download/backup restore/history operations. The exact pinned client wrappers supply raw measurements; both original outcomes and Actions attempt numbers are retained even when one fails. There are no automatic retries.

Rust uses its stated software renderer; Flutter uses the default Windows renderer. Flutter includes three 350 ms screenshot settle waits. Total elapsed time includes UI waits and variable public-network latency, so no speed ratio is inferred. CPU and working set are sampled; startup-to-visible-paint, GPU memory and energy are unavailable. A failed attempt remains failed even if a later separate Actions attempt succeeds. The matched current-source comparison has not yet run.

Current-source package runs and comparison must wait for the patched matching client builds to pass. The source/run/hash metadata artifacts are authoritative; this historical table cannot substitute for them.
