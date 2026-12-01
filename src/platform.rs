//! Optional native OS actions. Paths are passed as process environment values,
//! never interpolated into shell source code.
use crate::{Error, Result, installed, safe_relative};
use std::{path::Path, process::Command};

pub fn launch(target: &Path, relative_executable: &str) -> Result<()> {
    let receipt =
        installed(target)?.ok_or_else(|| Error::Invalid("No installed application".into()))?;
    safe_relative(relative_executable)?;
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
    safe_relative(relative_executable)?;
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
