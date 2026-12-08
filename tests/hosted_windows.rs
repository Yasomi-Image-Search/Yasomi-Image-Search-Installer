#![cfg(all(windows, feature = "gui"))]

use ed25519_dalek::{Signer, SigningKey};
use std::{fs, path::Path, process::Command};
use yasomi_installer::{hash_file, platform};

fn run(command: &mut Command) -> std::process::Output {
    let output = command.output().expect("start hosted lifecycle process");
    assert!(
        output.status.success(),
        "{command:?}\nstdout: {}\nstderr: {}",
        String::from_utf8_lossy(&output.stdout),
        String::from_utf8_lossy(&output.stderr)
    );
    output
}

fn copy_bundle(source: &Path, destination: &Path) {
    use std::os::windows::fs::MetadataExt;
    fs::create_dir_all(destination).unwrap();
    for entry in fs::read_dir(source).unwrap() {
        let entry = entry.unwrap();
        let metadata = fs::symlink_metadata(entry.path()).unwrap();
        assert_eq!(metadata.file_attributes() & 0x400, 0, "no reparse points");
        let target = destination.join(entry.file_name());
        if metadata.is_dir() {
            copy_bundle(&entry.path(), &target);
        } else {
            fs::copy(entry.path(), target).unwrap();
        }
    }
}

#[test]
#[ignore = "requires verified collected client artifacts on a hosted Windows runner"]
fn collected_client_upgrade_shortcuts_and_graphical_self_uninstall() {
    assert_eq!(std::env::var("GITHUB_ACTIONS").unwrap(), "true");
    let source = std::env::var_os("YASOMI_CLIENT_BUNDLE").expect("collected bundle");
    let edition = std::env::var("YASOMI_CLIENT_EDITION").unwrap();
    assert!(edition == "rust" || edition == "flutter");
    let (executable, shortcut_name) = if edition == "rust" {
        ("yasomi-desktop.exe", "Yasomi Rust")
    } else {
        ("yasomi_desktop.exe", "Yasomi Flutter")
    };
    let temp = tempfile::tempdir().unwrap();
    let package = temp.path().join("signed hosted package");
    let payload = package.join("payload").join(&edition);
    copy_bundle(Path::new(&source), &payload);
    fs::copy(
        env!("CARGO_BIN_EXE_yasomi-setup"),
        payload.join("yasomi-setup.exe"),
    )
    .unwrap();
    let key = SigningKey::from_bytes(&[37; 32]); // Public, test-only trust anchor.
    let public = hex::encode(key.verifying_key().as_bytes());
    let target = temp.path().join("installed client with spaces");
    for version in ["0.1.0", "0.2.0"] {
        run(Command::new(env!("CARGO_BIN_EXE_yasomi-package"))
            .arg(package.join("payload"))
            .args([version, "windows", "x86_64"])
            .arg(package.join("manifest.json")));
        let bytes = fs::read(package.join("manifest.json")).unwrap();
        fs::write(package.join("manifest.sig"), key.sign(&bytes).to_bytes()).unwrap();
        run(Command::new(env!("CARGO_BIN_EXE_yasomi-install"))
            .arg("install")
            .arg(&package)
            .arg(&target)
            .arg(&public)
            .arg(&edition));
        let relative = format!("{edition}/{executable}");
        platform::shortcuts(&target, &relative, shortcut_name, true, true).unwrap();
        platform::register_uninstall(&target, &format!("{edition}/yasomi-setup.exe")).unwrap();
        run(Command::new("powershell.exe")
            .args(["-NoProfile", "-STA", "-File"])
            .arg(Path::new(env!("CARGO_MANIFEST_DIR")).join("scripts/actions_windows_window.ps1"))
            .arg("-Executable")
            .arg(target.join(&edition).join(executable)));
        fs::write(target.join("qa-preferences.json"), b"preserved").unwrap();
    }
    run(Command::new("powershell.exe")
        .args(["-NoProfile", "-File"])
        .arg(
            Path::new(env!("CARGO_MANIFEST_DIR")).join("scripts/actions_windows_standard_user.ps1"),
        )
        .arg("-TestExecutable")
        .arg(std::env::current_exe().unwrap())
        .arg("-Package")
        .arg(&package)
        .arg("-Edition")
        .arg(&edition));
    let executable = target.join(&edition).join(executable);
    let before = hash_file(&executable).unwrap();
    fs::write(payload.join(executable.file_name().unwrap()), b"tampered").unwrap();
    let rejected = Command::new(env!("CARGO_BIN_EXE_yasomi-install"))
        .arg("install")
        .arg(&package)
        .arg(&target)
        .arg(&public)
        .arg(&edition)
        .output()
        .unwrap();
    assert!(!rejected.status.success());
    assert_eq!(hash_file(&executable).unwrap(), before);
    run(Command::new("powershell.exe")
        .args(["-NoProfile", "-STA", "-File"])
        .arg(Path::new(env!("CARGO_MANIFEST_DIR")).join("scripts/actions_windows_uninstall.ps1"))
        .arg("-Executable")
        .arg(target.join(&edition).join("yasomi-setup.exe"))
        .arg("-Target")
        .arg(&target)
        .arg("-ShortcutName")
        .arg(shortcut_name));
    assert!(!executable.exists());
    assert_eq!(
        fs::read(target.join("qa-preferences.json")).unwrap(),
        b"preserved"
    );
    assert_eq!(
        fs::read(
            temp.path()
                .join(".installed client with spaces-backup/qa-preferences.json")
        )
        .unwrap(),
        b"preserved"
    );
    // Both operations are idempotent and must find no remaining owned state.
    platform::remove_shortcuts(&target).unwrap();
    platform::unregister_uninstall(&target).unwrap();
}

#[test]
#[ignore = "invoked only by the hosted ephemeral standard-user helper"]
fn standard_user_child_lifecycle() {
    if std::env::var("YASOMI_STANDARD_USER_CHILD").as_deref() != Ok("1") {
        return;
    }
    assert_eq!(std::env::var("GITHUB_ACTIONS").unwrap(), "true");
    let package = std::path::PathBuf::from(std::env::var_os("YASOMI_STANDARD_PACKAGE").unwrap());
    let edition = std::env::var("YASOMI_CLIENT_EDITION").unwrap();
    assert!(edition == "rust" || edition == "flutter");
    let key = SigningKey::from_bytes(&[37; 32]);
    let manifest = yasomi_installer::verified_manifest(
        &package.join("manifest.json"),
        &package.join("manifest.sig"),
        &hex::encode(key.verifying_key().as_bytes()),
    )
    .unwrap();
    let temporary = tempfile::tempdir().unwrap();
    let target = temporary.path().join("standard user install");
    yasomi_installer::install(
        &manifest,
        &package.join("payload"),
        &target,
        &[edition.as_str()],
        |_, _| {},
    )
    .unwrap();
    let executable = if edition == "rust" {
        "yasomi-desktop.exe"
    } else {
        "yasomi_desktop.exe"
    };
    let shortcut_name = if edition == "rust" {
        "Yasomi Rust"
    } else {
        "Yasomi Flutter"
    };
    platform::shortcuts(
        &target,
        &format!("{edition}/{executable}"),
        shortcut_name,
        true,
        true,
    )
    .unwrap();
    platform::register_uninstall(&target, &format!("{edition}/yasomi-setup.exe")).unwrap();
    assert!(target.join(&edition).join(executable).is_file());
    fs::write(target.join("preferences.json"), b"standard user preserved").unwrap();
    yasomi_installer::uninstall(&target).unwrap();
    platform::remove_shortcuts(&target).unwrap();
    platform::unregister_uninstall(&target).unwrap();
    assert!(!target.join(&edition).join(executable).exists());
    assert_eq!(
        fs::read(target.join("preferences.json")).unwrap(),
        b"standard user preserved"
    );
}

#[test]
#[ignore = "requires account creation on a disposable hosted Windows runner"]
fn standard_user_fixture_lifecycle() {
    assert_eq!(std::env::var("GITHUB_ACTIONS").unwrap(), "true");
    let temporary = tempfile::tempdir().unwrap();
    let package = temporary.path().join("package");
    let payload = package.join("payload/rust");
    fs::create_dir_all(&payload).unwrap();
    // Installer executables are inert payload fixtures here; no client launch is claimed.
    for name in ["yasomi-desktop.exe", "yasomi-setup.exe"] {
        fs::copy(env!("CARGO_BIN_EXE_yasomi-setup"), payload.join(name)).unwrap();
    }
    run(Command::new(env!("CARGO_BIN_EXE_yasomi-package"))
        .arg(package.join("payload"))
        .args(["0.2.0", "windows", "x86_64"])
        .arg(package.join("manifest.json")));
    let key = SigningKey::from_bytes(&[37; 32]);
    let bytes = fs::read(package.join("manifest.json")).unwrap();
    fs::write(package.join("manifest.sig"), key.sign(&bytes).to_bytes()).unwrap();
    run(Command::new("powershell.exe")
        .args(["-NoProfile", "-File"])
        .arg(
            Path::new(env!("CARGO_MANIFEST_DIR")).join("scripts/actions_windows_standard_user.ps1"),
        )
        .arg("-TestExecutable")
        .arg(std::env::current_exe().unwrap())
        .arg("-Package")
        .arg(&package)
        .args(["-Edition", "rust"]));
}
