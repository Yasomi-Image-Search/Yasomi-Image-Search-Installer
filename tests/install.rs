use std::{fs, path::Path};
use yasomi_installer::*;

fn package(root: &Path, content: &[u8]) -> Manifest {
    fs::create_dir_all(root.join("rust")).unwrap();
    fs::write(root.join("rust/yasomi.exe"), content).unwrap();
    let (sha256, bytes) = hash_file(&root.join("rust/yasomi.exe")).unwrap();
    Manifest {
        schema: 1,
        version: "0.1.0".into(),
        platform: std::env::consts::OS.into(),
        architecture: std::env::consts::ARCH.into(),
        files: vec![FileEntry {
            path: "rust/yasomi.exe".into(),
            sha256,
            bytes,
            edition: "rust".into(),
            executable: true,
        }],
    }
}
#[test]
fn both_editions_install_and_uninstall_preserve_shared_preferences() {
    let tmp = tempfile::tempdir().unwrap();
    let payload = tmp.path().join("payload");
    let target = tmp.path().join("both editions");
    let mut manifest = package(&payload, b"rust client fixture");
    fs::create_dir_all(payload.join("flutter")).unwrap();
    fs::write(
        payload.join("flutter/yasomi.exe"),
        b"flutter client fixture",
    )
    .unwrap();
    let (sha256, bytes) = hash_file(&payload.join("flutter/yasomi.exe")).unwrap();
    manifest.files.push(FileEntry {
        path: "flutter/yasomi.exe".into(),
        edition: "flutter".into(),
        sha256,
        bytes,
        executable: true,
    });
    install(
        &manifest,
        &payload,
        &target,
        &["rust", "flutter"],
        |_, _| {},
    )
    .unwrap();
    assert_eq!(installed(&target).unwrap().unwrap().files.len(), 2);
    assert_eq!(
        fs::read(target.join("rust/yasomi.exe")).unwrap(),
        b"rust client fixture"
    );
    assert_eq!(
        fs::read(target.join("flutter/yasomi.exe")).unwrap(),
        b"flutter client fixture"
    );
    fs::write(target.join("shared-preferences.json"), b"preserved").unwrap();
    uninstall(&target).unwrap();
    assert!(!target.join("rust/yasomi.exe").exists());
    assert!(!target.join("flutter/yasomi.exe").exists());
    assert_eq!(
        fs::read(target.join("shared-preferences.json")).unwrap(),
        b"preserved"
    );
}

#[test]
fn refuses_a_new_unowned_target_created_during_staging() {
    let tmp = tempfile::tempdir().unwrap();
    let payload = tmp.path().join("payload");
    let target = tmp.path().join("installed");
    let manifest = package(&payload, b"binary fixture");
    let result = install(&manifest, &payload, &target, &["rust"], |_, _| {
        fs::create_dir(&target).unwrap();
        fs::write(target.join("user.json"), b"keep").unwrap();
    });
    assert!(result.is_err());
    assert_eq!(fs::read(target.join("user.json")).unwrap(), b"keep");
    assert!(!target.join("rust/yasomi.exe").exists());
    assert!(!tmp.path().join(".installed-backup").exists());
    assert!(!tmp.path().join(".installed-stage").exists());
}

#[test]
fn refuses_to_reactivate_an_installation_removed_during_staging() {
    let tmp = tempfile::tempdir().unwrap();
    let payload = tmp.path().join("payload");
    let target = tmp.path().join("installed");
    let mut manifest = package(&payload, b"binary fixture");
    install(&manifest, &payload, &target, &["rust"], |_, _| {}).unwrap();
    manifest.version = "0.2.0".into();
    let result = install(&manifest, &payload, &target, &["rust"], |_, _| {
        uninstall(&target).unwrap();
    });
    assert!(result.is_err());
    assert!(!target.exists());
    assert!(!tmp.path().join(".installed-backup").exists());
    assert!(!tmp.path().join(".installed-stage").exists());
}

#[test]
fn rejects_traversal_and_windows_special_paths() {
    for path in [
        "../escape",
        "/absolute",
        "C:/escape",
        "a\\b",
        "a/../b",
        "a//b",
        "CON.txt",
        "a/NUL",
        "a/b.",
        "a/b ",
        "a:b",
        "a/*.exe",
        "a/./b",
        "a/control\nname",
    ] {
        assert!(safe_relative(path).is_err(), "{path}");
    }
    assert!(safe_relative("rust/data/image.png").is_ok());
}
#[test]
fn clean_install_upgrade_and_uninstall_preserve_user_data() {
    let tmp = tempfile::tempdir().unwrap();
    let payload = tmp.path().join("payload");
    let target = tmp.path().join("installed");
    let mut manifest = package(&payload, b"first binary");
    let mut counts = vec![];
    install(&manifest, &payload, &target, &["rust"], |a, b| {
        counts.push((a, b))
    })
    .unwrap();
    assert_eq!(counts, [(1, 1)]);
    assert_eq!(installed(&target).unwrap().unwrap().version, "0.1.0");
    fs::write(target.join("preferences.json"), b"private preferences").unwrap();
    manifest = package(&payload, b"second binary");
    manifest.version = "0.2.0".into();
    install(&manifest, &payload, &target, &["rust"], |_, _| {}).unwrap();
    assert_eq!(
        fs::read(target.join("rust/yasomi.exe")).unwrap(),
        b"second binary"
    );
    assert_eq!(
        fs::read(tmp.path().join(".installed-backup/preferences.json")).unwrap(),
        b"private preferences"
    );
    // A second upgrade keeps both earlier versions without deleting user data.
    manifest = package(&payload, b"third binary");
    manifest.version = "0.3.0".into();
    install(&manifest, &payload, &target, &["rust"], |_, _| {}).unwrap();
    assert_eq!(
        fs::read(tmp.path().join(".installed-backup-1/rust/yasomi.exe")).unwrap(),
        b"second binary"
    );
    assert_eq!(installed(&target).unwrap().unwrap().version, "0.3.0");
    fs::write(target.join("user-favorites.json"), b"favorites").unwrap();
    fs::create_dir(target.join("untracked-empty-directory")).unwrap();
    uninstall(&target).unwrap();
    assert!(!target.join("rust/yasomi.exe").exists());
    assert_eq!(
        fs::read(target.join("user-favorites.json")).unwrap(),
        b"favorites"
    );
    assert!(target.join("untracked-empty-directory").is_dir());
}
#[test]
fn corrupted_upgrade_keeps_previous_installation() {
    let tmp = tempfile::tempdir().unwrap();
    let payload = tmp.path().join("payload");
    let target = tmp.path().join("installed");
    let manifest = package(&payload, b"known good");
    install(&manifest, &payload, &target, &["rust"], |_, _| {}).unwrap();
    fs::write(payload.join("rust/yasomi.exe"), b"tampered").unwrap();
    assert!(install(&manifest, &payload, &target, &["rust"], |_, _| {}).is_err());
    assert_eq!(
        fs::read(target.join("rust/yasomi.exe")).unwrap(),
        b"known good"
    );
    assert!(!tmp.path().join(".installed-stage").exists());
}
#[test]
fn never_overwrites_unowned_directory_or_wrong_platform() {
    let tmp = tempfile::tempdir().unwrap();
    let payload = tmp.path().join("payload");
    let target = tmp.path().join("installed");
    let mut manifest = package(&payload, b"binary");
    fs::create_dir(&target).unwrap();
    fs::write(target.join("important"), b"keep").unwrap();
    assert!(install(&manifest, &payload, &target, &["rust"], |_, _| {}).is_err());
    assert_eq!(fs::read(target.join("important")).unwrap(), b"keep");
    manifest.platform = "unsupported".into();
    assert!(
        install(
            &manifest,
            &payload,
            &tmp.path().join("other"),
            &["rust"],
            |_, _| {}
        )
        .is_err()
    );
}
#[test]
fn rejects_duplicate_paths_reserved_receipt_and_missing_edition() {
    let tmp = tempfile::tempdir().unwrap();
    let payload = tmp.path().join("payload");
    let mut manifest = package(&payload, b"binary");
    manifest.files.push(manifest.files[0].clone());
    assert!(validate_manifest(&manifest).is_err());
    manifest.files.pop();
    assert!(
        install(
            &manifest,
            &payload,
            &tmp.path().join("target"),
            &["flutter"],
            |_, _| {}
        )
        .is_err()
    );
    manifest.files[0].path = "yasomi-install.json".into();
    assert!(validate_manifest(&manifest).is_err());
    manifest.files[0].path = "rust/publisher.key".into();
    assert!(validate_manifest(&manifest).is_err());
}

#[test]
fn rejects_nonsemantic_versions_and_oversized_packages() {
    let tmp = tempfile::tempdir().unwrap();
    let mut manifest = package(&tmp.path().join("payload"), b"binary");
    manifest.version = "latest".into();
    assert!(validate_manifest(&manifest).is_err());
    manifest.version = "0.1.0".into();
    manifest.files[0].bytes = u64::MAX;
    assert!(validate_manifest(&manifest).is_err());
}
#[test]
fn verifies_exact_signed_bytes_and_rejects_tampering() {
    use ed25519_dalek::{Signer, SigningKey};
    let tmp = tempfile::tempdir().unwrap();
    let manifest = package(&tmp.path().join("payload"), b"binary");
    // Deterministic test key only; never used by release metadata.
    let key = SigningKey::from_bytes(&[42; 32]);
    let bytes = serde_json::to_vec(&manifest).unwrap();
    let manifest_path = tmp.path().join("manifest.json");
    let signature_path = tmp.path().join("manifest.sig");
    fs::write(&manifest_path, &bytes).unwrap();
    fs::write(&signature_path, key.sign(&bytes).to_bytes()).unwrap();
    let public = hex::encode(key.verifying_key().as_bytes());
    assert!(verified_manifest(&manifest_path, &signature_path, &public).is_ok());
    fs::write(&signature_path, [0; 65]).unwrap();
    assert!(verified_manifest(&manifest_path, &signature_path, &public).is_err());
    fs::write(&signature_path, key.sign(&bytes).to_bytes()).unwrap();
    fs::write(&manifest_path, b"{}").unwrap();
    assert!(verified_manifest(&manifest_path, &signature_path, &public).is_err());
}
