//! Optional native OS actions. Paths are passed as process environment values,
//! never interpolated into shell source code.
use crate::{Error, Result, installed, safe_relative};
use std::{path::Path, process::Command};

/// Windows cannot unlink a running executable. Run the authenticated installed
/// uninstaller from a temporary copy before removing receipt-owned binaries.
#[cfg(windows)]
pub fn relaunch_uninstaller_if_needed(args: &[std::ffi::OsString]) -> Result<bool> {
    if args.first().is_none_or(|arg| arg != "--uninstall") || args.len() < 2 {
        return Ok(false);
    }
    let current = std::env::current_exe()?;
    let target = std::fs::canonicalize(Path::new(&args[1]))?;
    if installed(&target)?.is_none() {
        return Err(Error::Invalid("No installed application".into()));
    }
    if !std::fs::canonicalize(&current)?.starts_with(&target) {
        return Ok(false);
    }
    let unique = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_err(|_| Error::Invalid("System clock is invalid".into()))?
        .as_nanos();
    let temporary = std::env::temp_dir().join(format!(
        "yasomi-uninstall-{}-{unique}.exe",
        std::process::id()
    ));
    let mut output = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&temporary)?;
    std::io::copy(&mut std::fs::File::open(&current)?, &mut output)?;
    output.sync_all()?;
    drop(output);
    Command::new(&temporary)
        .arg("--uninstall")
        .arg(std::path::absolute(Path::new(&args[1]))?)
        .arg("--temporary-uninstaller")
        .current_dir(std::env::temp_dir())
        .spawn()?;
    Ok(true)
}

#[cfg(windows)]
pub fn cleanup_temporary_uninstaller() -> Result<()> {
    use std::os::windows::process::CommandExt;
    let path = std::env::current_exe()?;
    let temp = std::fs::canonicalize(std::env::temp_dir())?;
    let name = path.file_name().unwrap_or_default().to_string_lossy();
    if std::fs::canonicalize(&path)?.parent() != Some(temp.as_path())
        || !name.starts_with("yasomi-uninstall-")
        || !name.ends_with(".exe")
    {
        return Err(Error::Invalid(
            "Refusing cleanup outside a temporary uninstaller".into(),
        ));
    }
    // The literal script takes all data through environment values, not source interpolation.
    Command::new("powershell.exe").args(["-NoProfile", "-NonInteractive", "-Command", "$ErrorActionPreference='Stop'; Wait-Process -Id ([int]$env:YASOMI_HELPER_PID) -ErrorAction SilentlyContinue; Remove-Item -LiteralPath $env:YASOMI_HELPER_PATH -ErrorAction SilentlyContinue"])
        .env("YASOMI_HELPER_PID", std::process::id().to_string()).env("YASOMI_HELPER_PATH", path).creation_flags(0x08000000).spawn()?;
    Ok(())
}

#[cfg(windows)]
fn uninstall_key(target: &Path) -> Result<String> {
    use sha2::{Digest, Sha256};
    let path = std::path::absolute(target)?
        .to_string_lossy()
        .to_lowercase();
    let digest = hex::encode(Sha256::digest(path.as_bytes()));
    Ok(format!(
        r"HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\YasomiImageSearch-{}",
        &digest[..16]
    ))
}

/// Register only a manifest-owned installer; HKCU never needs elevation.
#[cfg(windows)]
pub fn register_uninstall(target: &Path, relative_installer: &str) -> Result<()> {
    use std::os::windows::process::CommandExt;
    let receipt =
        installed(target)?.ok_or_else(|| Error::Invalid("No installed application".into()))?;
    crate::no_links(target, &safe_relative(relative_installer)?)?;
    if !receipt
        .files
        .iter()
        .any(|entry| entry == relative_installer)
    {
        return Err(Error::Invalid(
            "Uninstaller is not part of the authenticated package".into(),
        ));
    }
    let target = std::path::absolute(target)?;
    let executable = target.join(relative_installer);
    let command = format!(
        "\"{}\" --uninstall \"{}\"",
        executable.display(),
        target.display()
    );
    let key = uninstall_key(&target)?;
    for (name, value, kind) in [
        ("DisplayName", "Yasomi Image Search".to_string(), "REG_SZ"),
        ("DisplayVersion", receipt.version, "REG_SZ"),
        (
            "Publisher",
            "Yasomi Image Search contributors".to_string(),
            "REG_SZ",
        ),
        (
            "InstallLocation",
            target.to_string_lossy().into_owned(),
            "REG_SZ",
        ),
        ("UninstallString", command, "REG_SZ"),
        (
            "DisplayIcon",
            executable.to_string_lossy().into_owned(),
            "REG_SZ",
        ),
        ("NoModify", "1".to_string(), "REG_DWORD"),
        ("NoRepair", "1".to_string(), "REG_DWORD"),
    ] {
        let output = Command::new("reg.exe")
            .args(["add", &key, "/v", name, "/t", kind, "/d", &value, "/f"])
            .creation_flags(0x08000000)
            .output()?;
        if !output.status.success() {
            return Err(Error::Invalid(format!(
                "Uninstall registration failed: {}",
                String::from_utf8_lossy(&output.stderr)
            )));
        }
    }
    Ok(())
}

#[cfg(windows)]
pub fn unregister_uninstall(target: &Path) -> Result<()> {
    use std::os::windows::process::CommandExt;
    let key = uninstall_key(target)?;
    let query = Command::new("reg.exe")
        .args(["query", &key])
        .creation_flags(0x08000000)
        .output()?;
    if !query.status.success() {
        return Ok(());
    }
    let output = Command::new("reg.exe")
        .args(["delete", &key, "/f"])
        .creation_flags(0x08000000)
        .output()?;
    if !output.status.success() {
        return Err(Error::Invalid(
            "Could not remove per-user uninstall registration".into(),
        ));
    }
    Ok(())
}

pub fn launch(target: &Path, relative_executable: &str) -> Result<()> {
    let receipt =
        installed(target)?.ok_or_else(|| Error::Invalid("No installed application".into()))?;
    crate::no_links(target, &safe_relative(relative_executable)?)?;
    if !receipt
        .files
        .iter()
        .any(|entry| entry == relative_executable)
    {
        return Err(Error::Invalid(
            "Executable is not part of this installation".into(),
        ));
    }
    let executable = target.join(relative_executable);
    Command::new(&executable)
        .current_dir(executable.parent().unwrap_or(target))
        .spawn()?;
    Ok(())
}

#[cfg(windows)]
pub fn shortcuts(
    target: &Path,
    relative_executable: &str,
    name: &str,
    desktop: bool,
    start_menu: bool,
) -> Result<()> {
    use std::os::windows::process::CommandExt;
    let receipt =
        installed(target)?.ok_or_else(|| Error::Invalid("No installed application".into()))?;
    crate::no_links(target, &safe_relative(relative_executable)?)?;
    safe_relative(name)?;
    if !receipt
        .files
        .iter()
        .any(|entry| entry == relative_executable)
    {
        return Err(Error::Invalid(
            "Shortcut executable is not part of this installation".into(),
        ));
    }
    let executable = target.join(relative_executable);
    let script = r#"$ErrorActionPreference='Stop'; $shell=New-Object -ComObject WScript.Shell; $locations=@(); if($env:YASOMI_DESKTOP -eq '1'){$locations += [Environment]::GetFolderPath('Desktop')}; if($env:YASOMI_MENU -eq '1'){$locations += [Environment]::GetFolderPath('Programs')}; foreach($location in $locations){$path=Join-Path $location ($env:YASOMI_NAME+'.lnk'); if(Test-Path -LiteralPath $path){throw 'Shortcut already exists; preserve or remove it before retrying'}; $link=$shell.CreateShortcut($path); $link.TargetPath=$env:YASOMI_EXECUTABLE; $link.WorkingDirectory=Split-Path -LiteralPath $env:YASOMI_EXECUTABLE; $link.Description='Yasomi Image Search'; $link.Save()}"#;
    let output = Command::new("powershell.exe")
        .args(["-NoProfile", "-NonInteractive", "-Command", script])
        .env("YASOMI_EXECUTABLE", executable)
        .env("YASOMI_NAME", name)
        .env("YASOMI_DESKTOP", if desktop { "1" } else { "0" })
        .env("YASOMI_MENU", if start_menu { "1" } else { "0" })
        .creation_flags(0x08000000)
        .output()?;
    if !output.status.success() {
        return Err(Error::Invalid(format!(
            "Shortcut creation failed: {}",
            String::from_utf8_lossy(&output.stderr)
        )));
    }
    Ok(())
}

#[cfg(all(test, windows))]
mod tests {
    use super::*;

    #[test]
    #[ignore = "opt-in per-user registry round-trip using a unique temporary installation"]
    fn uninstall_registration_round_trip() {
        let temporary = tempfile::tempdir().unwrap();
        let target = temporary.path().join("Yasomi test install");
        std::fs::create_dir_all(target.join("rust")).unwrap();
        std::fs::write(target.join("rust/yasomi-setup.exe"), b"not executed").unwrap();
        std::fs::write(target.join("yasomi-install.json"), br#"{"application":"org.yasomi.image-search","version":"0.1.0","files":["rust/yasomi-setup.exe"]}"#).unwrap();
        struct Cleanup(std::path::PathBuf);
        impl Drop for Cleanup {
            fn drop(&mut self) {
                let _ = unregister_uninstall(&self.0);
            }
        }
        let _cleanup = Cleanup(target.clone());
        register_uninstall(&target, "rust/yasomi-setup.exe").unwrap();
        let query = Command::new("reg.exe")
            .args([
                "query",
                &uninstall_key(&target).unwrap(),
                "/v",
                "UninstallString",
            ])
            .output()
            .unwrap();
        assert!(query.status.success());
        assert!(String::from_utf8_lossy(&query.stdout).contains("--uninstall"));
        unregister_uninstall(&target).unwrap();
        assert!(
            !Command::new("reg.exe")
                .args(["query", &uninstall_key(&target).unwrap()])
                .output()
                .unwrap()
                .status
                .success()
        );
    }
}

#[cfg(not(windows))]
pub fn shortcuts(
    _target: &Path,
    _relative_executable: &str,
    _name: &str,
    desktop: bool,
    start_menu: bool,
) -> Result<()> {
    if desktop || start_menu {
        return Err(Error::Invalid(
            "Shortcut creation currently supports Windows only".into(),
        ));
    }
    Ok(())
}
