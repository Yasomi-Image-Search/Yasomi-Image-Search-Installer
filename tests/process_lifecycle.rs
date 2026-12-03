use ed25519_dalek::{Signer, SigningKey};
use std::{fs, path::Path, process::Command, time::Duration};

fn run(command: &mut Command) -> std::process::Output {
    let output = command
        .output()
        .expect("start real installer companion process");
    assert!(
        output.status.success(),
        "command: {command:?}\nstdout: {}\nstderr: {}",
        String::from_utf8_lossy(&output.stdout),
        String::from_utf8_lossy(&output.stderr)
    );
    output
}

fn sign_package(package: &Path, version: &str, key: &SigningKey) {
    run(Command::new(env!("CARGO_BIN_EXE_yasomi-package"))
        .arg(package.join("payload"))
        .arg(version)
        .arg(std::env::consts::OS)
        .arg(std::env::consts::ARCH)
        .arg(package.join("manifest.json")));
    let bytes = fs::read(package.join("manifest.json")).unwrap();
    fs::write(package.join("manifest.sig"), key.sign(&bytes).to_bytes()).unwrap();
}

#[test]
fn real_processes_install_launch_upgrade_reject_tampering_and_uninstall() {
    let temporary = tempfile::tempdir().unwrap();
    let package = temporary.path().join("package with spaces");
    let target = temporary.path().join("install with spaces");
    let payload = package.join("payload/rust");
    fs::create_dir_all(&payload).unwrap();
    let source = temporary.path().join("test-client.rs");
    // Test-only client, compiled for this host. It proves process launch, not full client UX.
    fs::write(&source, "fn main(){ if let Some(path)=std::env::var_os(\"YASOMI_TEST_LAUNCH_MARKER\"){std::fs::write(path,format!(\"launched:{}\",std::process::id())).unwrap();}} ").unwrap();
    let executable = payload.join(if cfg!(windows) {
        "yasomi-desktop.exe"
    } else {
        "yasomi-desktop"
    });
    run(Command::new("rustc")
        .arg("--crate-name")
        .arg("yasomi_test_client")
        .arg(&source)
        .arg("-o")
        .arg(&executable));
    let key = SigningKey::from_bytes(&[37; 32]);
    let public = hex::encode(key.verifying_key().as_bytes());
    sign_package(&package, "0.1.0", &key);
    let marker = temporary.path().join("launched-marker");
    run(Command::new(env!("CARGO_BIN_EXE_yasomi-install"))
        .arg("install")
        .arg(&package)
        .arg(&target)
        .arg(&public)
        .arg("rust")
        .arg("--launch")
        .env("YASOMI_TEST_LAUNCH_MARKER", &marker));
    for _ in 0..50 {
        if marker.exists() {
            break;
        }
        std::thread::sleep(Duration::from_millis(100));
    }
    let marker = fs::read_to_string(&marker).unwrap();
    let pid = marker
        .strip_prefix("launched:")
        .unwrap()
        .parse::<u32>()
        .unwrap();
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        // A written marker precedes process exit; Windows still locks that executable.
        run(Command::new("powershell.exe").args(["-NoProfile", "-NonInteractive", "-Command", "Wait-Process -Id ([int]$env:YASOMI_TEST_PID) -Timeout 10 -ErrorAction SilentlyContinue; if(Get-Process -Id ([int]$env:YASOMI_TEST_PID) -ErrorAction SilentlyContinue){exit 1}; exit 0"])
            .env("YASOMI_TEST_PID", pid.to_string()).creation_flags(0x08000000));
    }
    #[cfg(not(windows))]
    let _ = pid;
    let untracked = target.join("user-favorites.json");
    fs::write(&untracked, b"preserve me").unwrap();
    sign_package(&package, "0.2.0", &key);
    run(Command::new(env!("CARGO_BIN_EXE_yasomi-install"))
        .arg("install")
        .arg(&package)
        .arg(&target)
        .arg(&public)
        .arg("rust"));
    let receipt: serde_json::Value = serde_json::from_slice(
        &run(Command::new(env!("CARGO_BIN_EXE_yasomi-install"))
            .arg("inspect")
            .arg(&target))
        .stdout,
    )
    .unwrap();
    assert_eq!(receipt["version"], "0.2.0");
    assert_eq!(
        fs::read(
            temporary
                .path()
                .join(".install with spaces-backup/user-favorites.json")
        )
        .unwrap(),
        b"preserve me"
    );
    let installed_executable = target.join("rust").join(executable.file_name().unwrap());
    let installed_hash = yasomi_installer::hash_file(&installed_executable).unwrap();
    fs::write(&executable, b"corrupt payload").unwrap();
    let rejected = Command::new(env!("CARGO_BIN_EXE_yasomi-install"))
        .arg("install")
        .arg(&package)
        .arg(&target)
        .arg(&public)
        .arg("rust")
        .output()
        .unwrap();
    assert!(!rejected.status.success());
    assert_eq!(
        yasomi_installer::hash_file(&installed_executable).unwrap(),
        installed_hash
    );
    fs::write(target.join("user-favorites.json"), b"still preserve me").unwrap();
    let unconfirmed = Command::new(env!("CARGO_BIN_EXE_yasomi-install"))
        .arg("uninstall")
        .arg(&target)
        .output()
        .unwrap();
    assert!(!unconfirmed.status.success());
    assert!(installed_executable.exists());
    run(Command::new(env!("CARGO_BIN_EXE_yasomi-install"))
        .arg("uninstall")
        .arg(&target)
        .arg("--confirm"));
    assert!(!installed_executable.exists());
    assert_eq!(
        fs::read(target.join("user-favorites.json")).unwrap(),
        b"still preserve me"
    );
}

#[test]
#[ignore = "requires an explicitly supplied real client build"]
fn real_native_client_install_render_upgrade_and_uninstall() {
    let source = std::env::var_os("YASOMI_NATIVE_CLIENT_EXE")
        .expect("set YASOMI_NATIVE_CLIENT_EXE to the verified client executable");
    let expected_hash = std::env::var("YASOMI_NATIVE_CLIENT_SHA256")
        .expect("set YASOMI_NATIVE_CLIENT_SHA256 to its independently verified hash");
    assert_eq!(
        yasomi_installer::hash_file(Path::new(&source)).unwrap().0,
        expected_hash
    );
    let temp = tempfile::tempdir().unwrap();
    let package = temp.path().join("real native package");
    let payload = package.join("payload/rust");
    fs::create_dir_all(&payload).unwrap();
    let name = if cfg!(windows) {
        "yasomi-desktop.exe"
    } else {
        "yasomi-desktop"
    };
    fs::copy(source, payload.join(name)).unwrap();
    let key = SigningKey::from_bytes(&[37; 32]); // Test-only trust anchor.
    let public = hex::encode(key.verifying_key().as_bytes());
    let target = temp.path().join("installed native client");
    for version in ["0.1.0", "0.2.0"] {
        sign_package(&package, version, &key);
        run(Command::new(env!("CARGO_BIN_EXE_yasomi-install"))
            .arg("install")
            .arg(&package)
            .arg(&target)
            .arg(&public)
            .arg("rust"));
        assert_eq!(
            yasomi_installer::hash_file(&target.join("rust").join(name))
                .unwrap()
                .0,
            expected_hash
        );
        run(Command::new(target.join("rust").join(name))
            .arg("--smoke-test")
            .env("SLINT_BACKEND", "winit-software"));
        let receipt: serde_json::Value = serde_json::from_slice(
            &run(Command::new(env!("CARGO_BIN_EXE_yasomi-install"))
                .arg("inspect")
                .arg(&target))
            .stdout,
        )
        .unwrap();
        assert_eq!(receipt["version"], version);
        fs::write(
            target.join("qa-user-preferences.json"),
            b"preserved preferences",
        )
        .unwrap();
    }
    assert_eq!(
        fs::read(
            temp.path()
                .join(".installed native client-backup/qa-user-preferences.json")
        )
        .unwrap(),
        b"preserved preferences"
    );
    let executable = target.join("rust").join(name);
    fs::write(payload.join(name), b"tampered real client").unwrap();
    let rejected = Command::new(env!("CARGO_BIN_EXE_yasomi-install"))
        .arg("install")
        .arg(&package)
        .arg(&target)
        .arg(&public)
        .arg("rust")
        .output()
        .unwrap();
    assert!(!rejected.status.success());
    assert_eq!(
        yasomi_installer::hash_file(&executable).unwrap().0,
        expected_hash
    );
    run(Command::new(env!("CARGO_BIN_EXE_yasomi-install"))
        .arg("uninstall")
        .arg(&target)
        .arg("--confirm"));
    assert!(!executable.exists());
    assert_eq!(
        fs::read(target.join("qa-user-preferences.json")).unwrap(),
        b"preserved preferences"
    );
}
