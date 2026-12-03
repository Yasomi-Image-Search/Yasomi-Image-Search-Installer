//! Remove only installer-created shortcuts whose bytes and target are unchanged.
use crate::{Error, Result, hash_file};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::os::windows::process::CommandExt;
use std::{
    fs,
    io::Read,
    path::{Path, PathBuf},
    process::Command,
};

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct OwnedShortcut {
    link: PathBuf,
    target: PathBuf,
    sha256: String,
}

fn absolute(path: &Path) -> Result<PathBuf> {
    let path = std::path::absolute(path)?;
    let mut ancestor = path.as_path();
    let mut suffix = Vec::new();
    while !ancestor.exists() {
        suffix.push(
            ancestor
                .file_name()
                .ok_or_else(|| Error::Invalid("Invalid shortcut path".into()))?,
        );
        ancestor = ancestor
            .parent()
            .ok_or_else(|| Error::Invalid("Invalid shortcut ancestor".into()))?;
    }
    // COM expands DOS short names; retain that identity after the executable is removed.
    let canonical = fs::canonicalize(ancestor)?;
    let text = canonical.to_string_lossy();
    let mut expanded = if let Some(unc) = text.strip_prefix("\\\\?\\UNC\\") {
        PathBuf::from(format!("\\\\{unc}"))
    } else {
        PathBuf::from(text.strip_prefix("\\\\?\\").unwrap_or(&text))
    };
    for component in suffix.into_iter().rev() {
        expanded.push(component);
    }
    Ok(expanded)
}

fn shell(script: &str, values: &[(&str, &std::ffi::OsStr)]) -> Result<Vec<u8>> {
    let mut command = Command::new("powershell.exe");
    command
        .args(["-NoProfile", "-NonInteractive", "-Command", script])
        .creation_flags(0x08000000);
    for (name, value) in values {
        command.env(name, value);
    }
    let output = command.output()?;
    if !output.status.success() {
        return Err(Error::Invalid(format!(
            "Shortcut action failed: {}",
            String::from_utf8_lossy(&output.stderr)
        )));
    }
    Ok(output.stdout)
}
fn locations() -> Result<[PathBuf; 2]> {
    let bytes = shell(
        "$ErrorActionPreference='Stop'; ConvertTo-Json -Compress @([Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('Programs'))",
        &[],
    )?;
    Ok(serde_json::from_slice::<[String; 2]>(&bytes)?.map(PathBuf::from))
}
fn record_path(target: &Path) -> Result<PathBuf> {
    let base = std::env::var_os("LOCALAPPDATA")
        .ok_or_else(|| Error::Invalid("Local application-data directory unavailable".into()))?;
    let key = hex::encode(Sha256::digest(
        absolute(target)?
            .to_string_lossy()
            .to_lowercase()
            .as_bytes(),
    ));
    Ok(PathBuf::from(base)
        .join("Yasomi/Installer")
        .join(format!("shortcuts-{key}.json")))
}
fn executable_for(name: &str) -> Result<&'static str> {
    match name {
        "Yasomi Rust" => Ok("rust/yasomi-desktop.exe"),
        "Yasomi Flutter" => Ok("flutter/yasomi_desktop.exe"),
        _ => Err(Error::Invalid("Unknown Yasomi shortcut name".into())),
    }
}
fn records(path: &Path, target: &Path, locations: &[PathBuf; 2]) -> Result<Vec<OwnedShortcut>> {
    if !path.exists() {
        return Ok(vec![]);
    }
    let mut bytes = Vec::new();
    fs::File::open(path)?.take(65_537).read_to_end(&mut bytes)?;
    if bytes.len() > 65_536 {
        return Err(Error::Invalid(
            "Shortcut ownership metadata exceeds its size limit".into(),
        ));
    }
    let records: Vec<OwnedShortcut> = serde_json::from_slice(&bytes)?;
    if records.len() > 4 {
        return Err(Error::Invalid("Too many shortcut ownership records".into()));
    }
    let target = absolute(target)?;
    for record in &records {
        let name = record
            .link
            .file_stem()
            .and_then(|s| s.to_str())
            .ok_or_else(|| Error::Invalid("Invalid shortcut ownership path".into()))?;
        if record.link.extension().is_none_or(|e| e != "lnk")
            || !locations
                .iter()
                .any(|dir| record.link.parent() == Some(dir.as_path()))
            || record.target != target.join(executable_for(name)?.replace('/', "\\"))
            || !hex::decode(&record.sha256).is_ok_and(|h| h.len() == 32)
        {
            return Err(Error::Invalid("Unsafe shortcut ownership metadata".into()));
        }
    }
    Ok(records)
}
fn write_records(path: &Path, records: &[OwnedShortcut]) -> Result<()> {
    fs::create_dir_all(
        path.parent()
            .ok_or_else(|| Error::Invalid("Invalid shortcut state directory".into()))?,
    )?;
    // A corrupt/interrupted metadata write disables cleanup rather than widening it.
    fs::write(path, serde_json::to_vec_pretty(records)?)?;
    Ok(())
}
fn unchanged(record: &OwnedShortcut) -> bool {
    hash_file(&record.link).is_ok_and(|(hash, _)| hash == record.sha256)
}

pub fn create(
    target: &Path,
    relative_executable: &str,
    name: &str,
    desktop: bool,
    menu: bool,
) -> Result<()> {
    if relative_executable != executable_for(name)? {
        return Err(Error::Invalid(
            "Shortcut target and edition do not match".into(),
        ));
    }
    let dirs = locations()?;
    let record = record_path(target)?;
    create_at(
        target,
        relative_executable,
        name,
        [desktop, menu],
        &dirs,
        &record,
    )
}
fn create_at(
    target: &Path,
    relative_executable: &str,
    name: &str,
    selected: [bool; 2],
    dirs: &[PathBuf; 2],
    state: &Path,
) -> Result<()> {
    let target = absolute(target)?;
    let executable = target.join(relative_executable.replace('/', "\\"));
    let mut owned = records(state, &target, dirs)?;
    let links: Vec<_> = dirs
        .iter()
        .zip(selected)
        .filter(|(_, selected)| *selected)
        .map(|(dir, _)| dir.join(format!("{name}.lnk")))
        .collect();
    // Preflight every requested location before creating any shortcut.
    for link in &links {
        if link.exists()
            && !owned
                .iter()
                .any(|r| &r.link == link && r.target == executable && unchanged(r))
        {
            return Err(Error::Invalid(
                "An existing shortcut is not installer-owned; it was preserved".into(),
            ));
        }
    }
    for link in links {
        if link.exists() {
            continue;
        }
        let script = "$ErrorActionPreference='Stop'; if(Test-Path -LiteralPath $env:YASOMI_LINK){throw 'Shortcut appeared during creation; preserve it'}; $shell=New-Object -ComObject WScript.Shell; $link=$shell.CreateShortcut($env:YASOMI_LINK); $link.TargetPath=$env:YASOMI_EXECUTABLE; $link.WorkingDirectory=Split-Path -LiteralPath $env:YASOMI_EXECUTABLE; $link.Description='Yasomi Image Search'; $link.Save()";
        shell(
            script,
            &[
                ("YASOMI_LINK", link.as_os_str()),
                ("YASOMI_EXECUTABLE", executable.as_os_str()),
            ],
        )?;
        let (sha256, _) = hash_file(&link)?;
        owned.retain(|r| r.link != link);
        owned.push(OwnedShortcut {
            link,
            target: executable.clone(),
            sha256,
        });
        write_records(state, &owned)?;
    }
    Ok(())
}
pub fn remove(target: &Path) -> Result<()> {
    let dirs = locations()?;
    let path = record_path(target)?;
    remove_at(target, &dirs, &path)
}
fn remove_at(target: &Path, dirs: &[PathBuf; 2], state: &Path) -> Result<()> {
    let owned = records(state, target, dirs)?;
    for record in owned {
        if !unchanged(&record) {
            continue;
        }
        // Verify the exact bytes again in the same process that reads the COM target.
        let script = "$ErrorActionPreference='Stop'; if(Test-Path -LiteralPath $env:YASOMI_LINK){$stream=[IO.File]::OpenRead($env:YASOMI_LINK); try{$hash=[BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($stream)).Replace('-','')}finally{$stream.Dispose()}; if($hash -eq $env:YASOMI_HASH){$shell=New-Object -ComObject WScript.Shell; $link=$shell.CreateShortcut($env:YASOMI_LINK); if($link.TargetPath -eq $env:YASOMI_EXECUTABLE){Remove-Item -LiteralPath $env:YASOMI_LINK}}}";
        shell(
            script,
            &[
                ("YASOMI_LINK", record.link.as_os_str()),
                ("YASOMI_EXECUTABLE", record.target.as_os_str()),
                ("YASOMI_HASH", std::ffi::OsStr::new(&record.sha256)),
            ],
        )?;
    }
    if state.exists() {
        fs::remove_file(state)?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn owned_shortcuts_survive_upgrade_then_clean_up_without_touching_user_changes() {
        let temp = tempfile::tempdir().unwrap();
        let target = temp.path().join("Application");
        fs::create_dir_all(target.join("rust")).unwrap();
        fs::write(target.join("rust/yasomi-desktop.exe"), b"not executed").unwrap();
        let short = shell("$fso=New-Object -ComObject Scripting.FileSystemObject; Write-Output $fso.GetFolder($env:YASOMI_TARGET).ShortPath", &[("YASOMI_TARGET", target.as_os_str())]).unwrap();
        let alias = PathBuf::from(String::from_utf8(short).unwrap().trim());
        assert_eq!(absolute(&alias).unwrap(), absolute(&target).unwrap());
        let dirs = [temp.path().join("Desktop"), temp.path().join("Menu")];
        for dir in &dirs {
            fs::create_dir(dir).unwrap();
        }
        let state = temp.path().join("state.json");
        create_at(
            &alias,
            "rust/yasomi-desktop.exe",
            "Yasomi Rust",
            [true, true],
            &dirs,
            &state,
        )
        .unwrap();
        create_at(
            &target,
            "rust/yasomi-desktop.exe",
            "Yasomi Rust",
            [true, true],
            &dirs,
            &state,
        )
        .unwrap();
        let edited = dirs[0].join("Yasomi Rust.lnk");
        fs::write(&edited, b"user replacement").unwrap();
        let resolved = absolute(&alias).unwrap();
        fs::remove_file(target.join("rust/yasomi-desktop.exe")).unwrap();
        fs::remove_dir(target.join("rust")).unwrap();
        fs::remove_dir(&target).unwrap();
        remove_at(&resolved, &dirs, &state).unwrap();
        assert_eq!(fs::read(edited).unwrap(), b"user replacement");
        let remaining = dirs[1].join("Yasomi Rust.lnk");
        let details = if remaining.exists() {
            shell("$shell=New-Object -ComObject WScript.Shell; $link=$shell.CreateShortcut($env:YASOMI_LINK); Write-Output $link.TargetPath; Write-Output $env:YASOMI_EXECUTABLE",&[("YASOMI_LINK",remaining.as_os_str()),("YASOMI_EXECUTABLE",target.join("rust/yasomi-desktop.exe").as_os_str())]).unwrap()
        } else {
            vec![]
        };
        assert!(!remaining.exists(), "{}", String::from_utf8_lossy(&details));
        assert!(!state.exists());
    }
    #[test]
    fn preexisting_shortcuts_and_outside_records_are_preserved() {
        let temp = tempfile::tempdir().unwrap();
        let target = temp.path().join("Application");
        let dirs = [temp.path().join("Desktop"), temp.path().join("Menu")];
        for dir in &dirs {
            fs::create_dir(dir).unwrap();
        }
        let state = temp.path().join("state.json");
        let link = dirs[0].join("Yasomi Rust.lnk");
        fs::write(&link, b"existing user shortcut").unwrap();
        assert!(
            create_at(
                &target,
                "rust/yasomi-desktop.exe",
                "Yasomi Rust",
                [true, true],
                &dirs,
                &state
            )
            .is_err()
        );
        assert!(!dirs[1].join("Yasomi Rust.lnk").exists());
        let outside = temp.path().join("Yasomi Rust.lnk");
        fs::write(&outside, b"preserve outside").unwrap();
        fs::write(
            &state,
            serde_json::to_vec(&vec![OwnedShortcut {
                link: outside.clone(),
                target: std::path::absolute(&target)
                    .unwrap()
                    .join("rust/yasomi-desktop.exe"),
                sha256: hash_file(&outside).unwrap().0,
            }])
            .unwrap(),
        )
        .unwrap();
        assert!(remove_at(&target, &dirs, &state).is_err());
        assert_eq!(fs::read(outside).unwrap(), b"preserve outside");
    }
}
