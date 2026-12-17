#![cfg(all(windows, feature = "gui"))]

use ed25519_dalek::{Signer, SigningKey};
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeMap,
    fs,
    io::Write,
    os::windows::{fs::OpenOptionsExt, process::CommandExt},
    path::{Path, PathBuf},
    process::Command,
};
use yasomi_installer::{hash_file, installed};

fn run(command: &mut Command) {
    let output = command.output().expect("start hosted normal GUI helper");
    assert!(
        output.status.success(),
        "{command:?}\nstdout: {}\nstderr: {}",
        String::from_utf8_lossy(&output.stdout),
        String::from_utf8_lossy(&output.stderr)
    );
}

fn identity() -> String {
    assert_eq!(std::env::var("GITHUB_ACTIONS").unwrap(), "true");
    let values = [
        std::env::var("GITHUB_RUN_ID").unwrap(),
        std::env::var("GITHUB_RUN_ATTEMPT").unwrap(),
    ];
    assert!(
        values
            .iter()
            .all(|value| !value.is_empty() && value.bytes().all(|byte| byte.is_ascii_digit()))
    );
    format!("yasomi-normal-gui-{}-{}", values[0], values[1])
}

fn root() -> PathBuf {
    use std::os::windows::fs::MetadataExt;
    let root = PathBuf::from(std::env::var_os("YASOMI_GUI_QA_ROOT").unwrap());
    let temporary = fs::canonicalize(std::env::var_os("RUNNER_TEMP").unwrap()).unwrap();
    assert_eq!(fs::canonicalize(root.parent().unwrap()).unwrap(), temporary);
    assert_eq!(root.file_name().unwrap().to_string_lossy(), identity());
    assert_eq!(
        fs::read_to_string(root.join("owned-marker")).unwrap(),
        identity()
    );
    assert_eq!(
        fs::symlink_metadata(&root).unwrap().file_attributes() & 0x400,
        0,
        "owned fixture root may not be a reparse point"
    );
    root
}

#[test]
#[ignore = "creates ephemeral trust only on a disposable hosted Windows runner"]
fn prepare_normal_gui_anchor() {
    let name = identity();
    let root = PathBuf::from(std::env::var_os("RUNNER_TEMP").unwrap()).join(&name);
    fs::create_dir(&root).expect("preserve any unexpected existing fixture directory");
    fs::write(root.join("owned-marker"), &name).unwrap();
    // Capture RNG output in memory only; never print private bytes or command output.
    let output = Command::new("powershell.exe").args(["-NoProfile", "-NonInteractive", "-Command", "$b=New-Object byte[] 32; $r=[Security.Cryptography.RandomNumberGenerator]::Create(); try {$r.GetBytes($b); [BitConverter]::ToString($b).Replace('-','')} finally {$r.Dispose()}"]).creation_flags(0x08000000).output().unwrap();
    assert!(output.status.success(), "ephemeral test RNG failed");
    let bytes: [u8; 32] = hex::decode(
        String::from_utf8(output.stdout)
            .unwrap_or_else(|_| panic!("RNG output must be ASCII"))
            .trim(),
    )
    .unwrap()
    .try_into()
    .unwrap_or_else(|_| panic!("RNG requires exactly 32 bytes"));
    let key = SigningKey::from_bytes(&bytes);
    fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(root.join("ephemeral.key"))
        .unwrap()
        .write_all(&bytes)
        .unwrap();
    let mut environment = fs::OpenOptions::new()
        .append(true)
        .open(std::env::var_os("GITHUB_ENV").unwrap())
        .unwrap();
    writeln!(
        environment,
        "YASOMI_GUI_QA_ROOT={}\nYASOMI_GUI_QA_PUBLIC_KEY={}",
        root.display(),
        hex::encode(key.verifying_key().as_bytes())
    )
    .unwrap();
}

fn copy(source: &Path, destination: &Path) {
    use std::os::windows::fs::MetadataExt;
    fs::create_dir_all(destination).unwrap();
    for entry in fs::read_dir(source).unwrap() {
        let entry = entry.unwrap();
        let metadata = fs::symlink_metadata(entry.path()).unwrap();
        assert_eq!(
            metadata.file_attributes() & 0x400,
            0,
            "no reparse-point payloads"
        );
        let target = destination.join(entry.file_name());
        if metadata.is_dir() {
            copy(&entry.path(), &target);
        } else {
            fs::copy(entry.path(), target).unwrap();
        }
    }
}

fn inventory(root: &Path) -> BTreeMap<String, (String, u64)> {
    let mut files = BTreeMap::new();
    fn scan(base: &Path, path: &Path, files: &mut BTreeMap<String, (String, u64)>) {
        for entry in fs::read_dir(path).unwrap() {
            let entry = entry.unwrap();
            if entry.file_type().unwrap().is_dir() {
                scan(base, &entry.path(), files);
            } else {
                files.insert(
                    entry
                        .path()
                        .strip_prefix(base)
                        .unwrap()
                        .to_string_lossy()
                        .to_string(),
                    hash_file(&entry.path()).unwrap(),
                );
            }
        }
    }
    scan(root, root, &mut files);
    files
}

#[test]
#[ignore = "requires the owned public-test-anchor release copy on a hosted Windows runner"]
fn normal_gui_install_upgrade_and_failure_preservation() {
    let root = root();
    let seed: [u8; 32] = fs::read(root.join("ephemeral.key"))
        .unwrap()
        .try_into()
        .unwrap_or_else(|_| panic!("ephemeral seed requires exactly 32 bytes"));
    fs::remove_file(root.join("ephemeral.key")).unwrap();
    let key = SigningKey::from_bytes(&seed);
    assert_eq!(
        hex::encode(key.verifying_key().as_bytes()),
        std::env::var("YASOMI_GUI_QA_PUBLIC_KEY").unwrap()
    );
    let setup = root.join("configured-test-setup.exe");
    assert!(setup.is_file());
    let original = root.join("original-unset-trust-setup.exe");
    let target = root.join("installed target with spaces");
    let preferences = root.join("separate user data/preferences.json");
    fs::create_dir(preferences.parent().unwrap()).unwrap();
    fs::write(
        &preferences,
        b"preferences outside binary directory must survive",
    )
    .unwrap();
    let evidence = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("qa/normal-gui");
    fs::create_dir_all(&evidence).unwrap();
    let actual_bundle = std::env::var_os("YASOMI_GUI_QA_CLIENT_BUNDLE").map(PathBuf::from);
    let selection = actual_bundle
        .as_ref()
        .map(|_| std::env::var("YASOMI_GUI_QA_CLIENT_EDITION").unwrap());
    let editions = match selection.as_deref() {
        Some("rust") => vec!["rust"],
        Some("flutter") => vec!["flutter"],
        Some("both") | None => vec!["rust", "flutter"],
        Some(_) => panic!("unknown qualified client selection"),
    };
    let fixture = root.join("fixture source.rs");
    if actual_bundle.is_none() {
        fs::write(&fixture, r#"fn main(){let me=std::env::current_exe().unwrap();let root=std::env::var_os("YASOMI_GUI_QA_LAUNCH_MARKERS").unwrap();let name=me.file_name().unwrap().to_string_lossy().to_string()+".txt";std::fs::write(std::path::PathBuf::from(root).join(name),std::process::id().to_string()).unwrap();std::thread::sleep(std::time::Duration::from_secs(2));}"#).unwrap();
    }
    let mut cases = BTreeMap::new();
    for (name, version) in [
        ("install", "0.1.0"),
        ("upgrade", "0.2.0"),
        ("bad-signature", "0.3.0"),
        ("bad-payload", "0.3.0"),
        ("locked-activation", "0.3.0"),
    ] {
        let package = root.join(name);
        fs::create_dir(&package).unwrap();
        fs::copy(&setup, package.join("yasomi-setup.exe")).unwrap();
        for &edition in &editions {
            let payload = package.join("payload").join(edition);
            fs::create_dir_all(&payload).unwrap();
            if let Some(source) = &actual_bundle {
                if selection.as_deref() == Some("both") {
                    copy(&source.join("payload").join(edition), &payload);
                } else {
                    copy(source, &payload);
                }
            } else {
                let executable = if edition == "rust" {
                    "yasomi-desktop.exe"
                } else {
                    "yasomi_desktop.exe"
                };
                run(Command::new("rustc")
                    .arg("--crate-name")
                    .arg("yasomi_gui_inert_fixture")
                    .arg(&fixture)
                    .arg("-o")
                    .arg(payload.join(executable)));
                for block in 0..16 {
                    fs::write(
                        payload.join(format!("fixture-block-{block:02}.bin")),
                        vec![0x3c; 512 * 1024],
                    )
                    .unwrap();
                }
                fs::copy(&original, payload.join("yasomi-setup.exe")).unwrap();
            }
            fs::write(payload.join("qa-version.txt"), version).unwrap();
        }
        run(Command::new(env!("CARGO_BIN_EXE_yasomi-package"))
            .arg(package.join("payload"))
            .args([version, "windows", "x86_64"])
            .arg(package.join("manifest.json")));
        let manifest = fs::read(package.join("manifest.json")).unwrap();
        let mut signature = key.sign(&manifest).to_bytes();
        if name == "bad-signature" {
            signature[0] ^= 0x80;
        }
        fs::write(package.join("manifest.sig"), signature).unwrap();
        fs::copy(
            package.join("manifest.json"),
            evidence.join(format!("{name}-manifest.json")),
        )
        .unwrap();
        if name == "bad-payload" {
            fs::write(
                package
                    .join("payload")
                    .join(editions[0])
                    .join("qa-version.txt"),
                b"corrupt after signing",
            )
            .unwrap();
        }
        cases.insert(name, package);
    }
    let markers = root.join("launch markers");
    fs::create_dir(&markers).unwrap();
    let invoke = |name: &str, action: &str, success: bool| {
        let expected_version = if name == "install" { "0.1.0" } else { "0.2.0" };
        let configuration = root.join(format!("{name}-{action}.json"));
        fs::write(&configuration, serde_json::to_vec_pretty(&serde_json::json!({"package": cases[name], "target": target, "editions": editions, "action": action, "expect_success": success, "fixture_payload": actual_bundle.is_none(), "launch_markers": markers, "evidence": evidence, "case": name, "expected_version": expected_version})).unwrap()).unwrap();
        run(Command::new("powershell.exe")
            .args(["-NoProfile", "-NonInteractive", "-STA", "-File"])
            .arg(
                Path::new(env!("CARGO_MANIFEST_DIR"))
                    .join("scripts/actions_windows_gui_install.ps1"),
            )
            .arg("-Configuration")
            .arg(configuration)
            .creation_flags(0x08000000));
    };
    let verify_client_bytes = || {
        if let Some(source) = &actual_bundle {
            for &edition in &editions {
                let expected = if selection.as_deref() == Some("both") {
                    source.join("payload").join(edition)
                } else {
                    source.clone()
                };
                let installed = inventory(&target.join(edition));
                for (relative, bytes) in inventory(&expected) {
                    assert_eq!(
                        installed.get(&relative),
                        Some(&bytes),
                        "{edition}/{relative}"
                    );
                }
            }
        }
    };
    invoke("install", "install", true);
    assert_eq!(installed(&target).unwrap().unwrap().version, "0.1.0");
    verify_client_bytes();
    invoke("upgrade", "install", true);
    assert_eq!(installed(&target).unwrap().unwrap().version, "0.2.0");
    verify_client_bytes();
    assert_eq!(
        fs::read(&preferences).unwrap(),
        b"preferences outside binary directory must survive"
    );
    let baseline = inventory(&target);
    for name in ["bad-signature", "bad-payload", "locked-activation"] {
        let lock = (name == "locked-activation").then(|| {
            fs::OpenOptions::new()
                .read(true)
                .share_mode(0)
                .open(target.join(editions[0]).join("qa-version.txt"))
                .unwrap()
        });
        invoke(name, "install", false);
        drop(lock);
        assert_eq!(
            inventory(&target),
            baseline,
            "failed GUI install changed previous installation: {name}"
        );
        assert_eq!(installed(&target).unwrap().unwrap().version, "0.2.0");
    }
    invoke("upgrade", "uninstall", true);
    assert!(installed(&target).unwrap().is_none());
    assert_eq!(
        fs::read(&preferences).unwrap(),
        b"preferences outside binary directory must survive"
    );
    let origin = if actual_bundle.is_some() {
        Some(
            serde_json::from_slice::<serde_json::Value>(
                &fs::read(std::env::var_os("YASOMI_GUI_QA_CLIENT_ORIGIN").unwrap()).unwrap(),
            )
            .unwrap(),
        )
    } else {
        None
    };
    let fingerprint = hex::encode(Sha256::digest(key.verifying_key().as_bytes()));
    fs::write(evidence.join("scope.json"), serde_json::to_vec_pretty(&serde_json::json!({"source_commit": std::env::var("GITHUB_SHA").unwrap(), "fixture_payload": actual_bundle.is_none(), "client_origin": origin, "test_anchor_sha256": fingerprint, "normal_gui_action": true, "production_signing": false, "private_key_removed": !root.join("ephemeral.key").exists(), "preferences_preserved": true, "failed_installations_preserved_exact_previous_files": true})).unwrap()).unwrap();
}
