//! Offline command-line companion for verified administration and lifecycle tests.
use std::path::Path;
use yasomi_installer::{install, installed, platform, uninstall, verified_manifest};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    match args.first().map(String::as_str) {
        Some("install") if args.len() == 5 || (args.len() == 6 && args[5] == "--launch") => {
            let package = Path::new(&args[1]);
            let target = Path::new(&args[2]);
            let manifest = verified_manifest(
                &package.join("manifest.json"),
                &package.join("manifest.sig"),
                &args[3],
            )?;
            let editions: Vec<_> = args[4].split(',').collect();
            install(&manifest, &package.join("payload"), target, &editions, |done, total| {
                println!("Verified {done}/{total} files");
            })?;
            if args.len() == 6 {
                for edition in editions {
                    let executable = match (edition, cfg!(windows)) {
                        ("rust", true) => "rust/yasomi-desktop.exe",
                        ("rust", false) => "rust/yasomi-desktop",
                        ("flutter", true) => "flutter/yasomi_desktop.exe",
                        ("flutter", false) => "flutter/yasomi_desktop",
                        _ => return Err("Unsupported edition".into()),
                    };
                    platform::launch(target, executable)?;
                }
            }
        }
        Some("inspect") if args.len() == 2 => {
            println!("{}", serde_json::to_string_pretty(&installed(Path::new(&args[1]))?)?);
        }
        Some("uninstall") if args.len() == 3 && args[2] == "--confirm" => {
            let resolved = std::fs::canonicalize(&args[1])?;
            uninstall(Path::new(&args[1]))?;
            platform::remove_shortcuts(&resolved)?;
            #[cfg(windows)]
            platform::unregister_uninstall(Path::new(&args[1]))?;
        }
        _ => return Err("Usage:\n  yasomi-install install PACKAGE TARGET TRUSTED_PUBLIC_KEY rust[,flutter] [--launch]\n  yasomi-install inspect TARGET\n  yasomi-install uninstall TARGET --confirm\nOnly authenticated offline packages are accepted. --launch explicitly executes the installed client.".into()),
    }
    Ok(())
}
