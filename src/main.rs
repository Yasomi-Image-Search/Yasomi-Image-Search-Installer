#![cfg_attr(target_os = "windows", windows_subsystem = "windows")]

mod fonts;
use slint::ComponentHandle;
use std::path::PathBuf;
use yasomi_installer::{install, installed, uninstall, verified_manifest};
slint::include_modules!();

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    #[cfg(windows)]
    if yasomi_installer::platform::relaunch_uninstaller_if_needed(&args)? {
        return Ok(());
    }
    fonts::initialize()?;
    let ui = SetupWindow::new()?;
    ui.set_windows_shortcuts(cfg!(windows));
    ui.set_updates_supported(cfg!(feature = "updates"));
    if args.iter().any(|arg| arg == "--advanced-import") {
        ui.set_advanced_import(true);
    }
    let publisher_key = option_env!("YASOMI_RELEASE_PUBLIC_KEY").unwrap_or("");
    ui.set_public_key(publisher_key.into());
    ui.set_publisher_configured(!publisher_key.is_empty());
    if let Some(directory) = std::env::current_exe()?.parent() {
        ui.set_package_directory(directory.to_string_lossy().as_ref().into());
    }
    if publisher_key.is_empty() {
        ui.set_status("Choose your editions and installation location. Production installation becomes available in an authenticated release build.".into());
    }
    let base = std::env::var_os("LOCALAPPDATA")
        .map(PathBuf::from)
        .unwrap_or_else(|| {
            std::env::var_os("HOME")
                .map(PathBuf::from)
                .unwrap_or_default()
                .join(".local/share")
        });
    ui.set_destination(
        base.join("Yasomi/Applications")
            .to_string_lossy()
            .as_ref()
            .into(),
    );
    if let Some(pair) = args.windows(2).find(|a| a[0] == "--destination") {
        ui.set_destination(pair[1].to_string_lossy().as_ref().into());
    }
    if args.first().is_some_and(|arg| arg == "--uninstall") {
        if args.len() != 2 && !(args.len() == 3 && args[2] == "--temporary-uninstaller") {
            return Err("Usage: yasomi-setup --uninstall INSTALL_DIRECTORY".into());
        }
        ui.set_destination(args[1].to_string_lossy().as_ref().into());
        ui.set_status(
            "Review the installation directory, then click Uninstall files twice to confirm."
                .into(),
        );
    }
    let weak = ui.as_weak();
    ui.on_install_requested(move || {
        let Some(ui) = weak.upgrade() else { return };
        let package = PathBuf::from(ui.get_package_directory().as_str());
        let destination = PathBuf::from(ui.get_destination().as_str());
        let key = ui.get_public_key().to_string();
        let rust = ui.get_rust_edition();
        let flutter = ui.get_flutter_edition();
        let desktop_shortcut = ui.get_desktop_shortcut();
        let menu_shortcut = ui.get_menu_shortcut();
        let launch_after = ui.get_launch_after();
        ui.set_busy(true);
        ui.set_progress(0.);
        ui.set_status("Authenticating release metadata…".into());
        let weak = ui.as_weak();
        std::thread::spawn(move || {
            let result = (|| {
                let manifest = verified_manifest(
                    &package.join("manifest.json"),
                    &package.join("manifest.sig"),
                    &key,
                )?;
                let mut editions = Vec::new();
                if rust {
                    editions.push("rust");
                }
                if flutter {
                    editions.push("flutter");
                }
                install(
                    &manifest,
                    &package.join("payload"),
                    &destination,
                    &editions,
                    |done, total| {
                        let _ = weak.upgrade_in_event_loop(move |ui| {
                            ui.set_progress(done as f32 / total as f32);
                            ui.set_status(format!("Verified {done} of {total} files").into());
                        });
                    },
                )
            })();
            let message = match result {
                Ok(()) => {
                    let mut warnings = Vec::new();
                    let mut executables = Vec::new();
                    if rust { executables.push((if cfg!(windows) { "rust/yasomi-desktop.exe" } else { "rust/yasomi-desktop" }, "Yasomi Rust")); }
                    if flutter { executables.push((if cfg!(windows) { "flutter/yasomi_desktop.exe" } else { "flutter/yasomi_desktop" }, "Yasomi Flutter")); }
                    for (executable, name) in executables {
                        if (desktop_shortcut || menu_shortcut)
                            && let Err(error) = yasomi_installer::platform::shortcuts(&destination, executable, name, desktop_shortcut, menu_shortcut) {
                            warnings.push(error.to_string());
                        }
                        if launch_after && let Err(error) = yasomi_installer::platform::launch(&destination, executable) {
                            warnings.push(error.to_string());
                        }
                    }
                    #[cfg(windows)]
                    {
                        let installer = if rust { "rust/yasomi-setup.exe" } else { "flutter/yasomi-setup.exe" };
                        if let Ok(Some(receipt)) = installed(&destination)
                            && receipt.files.iter().any(|file| file == installer)
                            && let Err(error) = yasomi_installer::platform::register_uninstall(&destination, installer) {
                            warnings.push(error.to_string());
                        }
                    }
                    if warnings.is_empty() { "Installation complete. Preferences outside the application directory were preserved.".to_string() }
                    else { format!("Installed successfully. Optional actions need attention: {}", warnings.join("; ")) }
                }
                Err(error) => format!("Installation stopped: {error}"),
            };
            let _ = weak.upgrade_in_event_loop(move |ui| {
                ui.set_busy(false);
                ui.set_status(message.into());
                ui.invoke_inspect_requested();
            });
        });
    });
    let weak = ui.as_weak();
    ui.on_inspect_requested(move || {
        let Some(ui) = weak.upgrade() else { return };
        let destination = PathBuf::from(ui.get_destination().as_str());
        ui.set_busy(true);
        let weak = ui.as_weak();
        std::thread::spawn(move || {
            let message = match installed(&destination) {
                Ok(Some(receipt)) => format!("Installed version: {}", receipt.version),
                Ok(None) => "No installation found at this location.".into(),
                Err(error) => error.to_string(),
            };
            let _ = weak.upgrade_in_event_loop(move |ui| {
                ui.set_busy(false);
                ui.set_installed_version(message.into());
            });
        });
    });
    ui.invoke_inspect_requested();
    let weak = ui.as_weak();
    ui.on_open_releases_requested(move || {
        let weak = weak.clone();
        std::thread::spawn(move || {
            if let Err(error) = yasomi_installer::platform::open_releases() {
                let _ = weak.upgrade_in_event_loop(move |ui| {
                    ui.set_status(format!("Could not open the releases page: {error}").into())
                });
            }
        });
    });
    let weak = ui.as_weak();
    // A second click is an explicit confirmation; editing the path resets it.
    let confirmation = std::rc::Rc::new(std::cell::RefCell::new(None::<String>));
    ui.on_uninstall_requested(move || {
        let Some(ui) = weak.upgrade() else { return };
        let path = ui.get_destination().to_string();
        if confirmation.borrow().as_ref() != Some(&path) {
            *confirmation.borrow_mut() = Some(path);
            ui.set_status(
                "Click Uninstall files again to confirm removal of tracked application files."
                    .into(),
            );
            return;
        }
        *confirmation.borrow_mut() = None;
        let destination = PathBuf::from(path);
        ui.set_busy(true);
        let weak = ui.as_weak();
        std::thread::spawn(move || {
            let result = std::fs::canonicalize(&destination)
                .map_err(yasomi_installer::Error::from)
                .and_then(|resolved| {
                    uninstall(&destination)?;
                    Ok(resolved)
                });
            let message = match result {
                Ok(resolved) => {
                    if let Err(error) = yasomi_installer::platform::remove_shortcuts(&resolved) {
                        let _ = weak.upgrade_in_event_loop(move |ui| {
                            ui.set_busy(false);
                            ui.set_status(
                                format!("Files removed; shortcut cleanup needs attention: {error}")
                                    .into(),
                            );
                        });
                        return;
                    }
                    #[cfg(windows)]
                    if let Err(error) =
                        yasomi_installer::platform::unregister_uninstall(&destination)
                    {
                        let _ = weak.upgrade_in_event_loop(move |ui| {
                            ui.set_busy(false);
                            ui.set_status(
                                format!(
                                    "Files removed; uninstall registration needs attention: {error}"
                                )
                                .into(),
                            );
                        });
                        return;
                    }
                    "Application files removed. Untracked data and preferences were preserved."
                        .into()
                }
                Err(error) => format!("Uninstall stopped: {error}"),
            };
            let _ = weak.upgrade_in_event_loop(move |ui| {
                ui.set_busy(false);
                ui.set_status(message.into());
                ui.invoke_inspect_requested();
            });
        });
    });
    #[cfg(feature = "updates")]
    {
        let weak = ui.as_weak();
        ui.on_update_check_requested(move || {
            let Some(ui) = weak.upgrade() else { return };
            let channel = if ui.get_prerelease_updates() { yasomi_installer::updates::Channel::Prerelease } else { yasomi_installer::updates::Channel::Stable };
            ui.set_busy(true);
            ui.set_status("Checking authenticated release metadata…".into());
            let weak = ui.as_weak();
            std::thread::spawn(move || {
                let message = match yasomi_installer::updates::check(env!("CARGO_PKG_VERSION"), channel, option_env!("YASOMI_RELEASE_PUBLIC_KEY").unwrap_or("")) {
                    Ok(Some(release)) => {
                        if release.assets.iter().any(|asset| asset.edition == "installer" && asset.platform == std::env::consts::OS && asset.architecture == std::env::consts::ARCH) {
                            format!("Version {} is available. {} Open the Installer repository's Releases page to review and download it.", release.version, release.release_notes.chars().take(240).collect::<String>())
                        } else { format!("Version {} exists, but no installer package matches this system.", release.version) }
                    },
                    Ok(None) => "No newer release is available in this channel.".into(),
                    Err(error) => format!("Update check stopped: {error}"),
                };
                let _ = weak.upgrade_in_event_loop(move |ui| { ui.set_busy(false); ui.set_status(message.into()); });
            });
        });
    }
    let snapshot_worker = std::sync::Arc::new(std::sync::Mutex::new(None));
    if std::env::args().any(|arg| arg == "--smoke-test") {
        let weak = ui.as_weak();
        let worker = snapshot_worker.clone();
        let snapshot_path = args
            .windows(2)
            .find(|a| a[0] == "--snapshot")
            .map(|a| PathBuf::from(&a[1]));
        slint::Timer::single_shot(std::time::Duration::from_millis(500), move || {
            if let Some(ui) = weak.upgrade() {
                if let Some(path) = snapshot_path {
                    let pixels = ui
                        .window()
                        .take_snapshot()
                        .map(|pixels| (pixels.width(), pixels.height(), pixels.as_bytes().to_vec()))
                        .map_err(|e| e.to_string());
                    *worker.lock().expect("snapshot worker") =
                        Some(std::thread::spawn(move || -> Result<(), String> {
                            let (width, height, bytes) = pixels?;
                            let file = std::fs::File::create(path).map_err(|e| e.to_string())?;
                            let mut encoder = png::Encoder::new(file, width, height);
                            encoder.set_color(png::ColorType::Rgba);
                            encoder.set_depth(png::BitDepth::Eight);
                            let mut writer = encoder.write_header().map_err(|e| e.to_string())?;
                            writer.write_image_data(&bytes).map_err(|e| e.to_string())?;
                            Ok(())
                        }));
                }
                let _ = ui.hide();
            }
        });
    }
    ui.run()?;
    if let Some(worker) = snapshot_worker.lock().expect("snapshot worker").take() {
        worker.join().map_err(|_| "Snapshot encoder stopped")??;
    }
    #[cfg(windows)]
    if args.iter().any(|arg| arg == "--temporary-uninstaller") {
        yasomi_installer::platform::cleanup_temporary_uninstaller()?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn native_setup_defaults_and_install_gates() {
        i_slint_backend_testing::init_no_event_loop();
        let ui = SetupWindow::new().unwrap();
        assert!(ui.get_rust_edition());
        assert!(!ui.get_flutter_edition());
        assert!(!ui.get_advanced_import());
        assert!(!ui.get_can_install());
        ui.set_advanced_import(true);
        ui.set_package_directory("test-package".into());
        assert!(!ui.get_can_install());
        ui.set_public_key("a".repeat(64).into());
        assert!(ui.get_can_install());
        ui.set_busy(true);
        assert!(!ui.get_can_install());
        ui.set_busy(false);
        ui.set_rust_edition(false);
        assert!(!ui.get_can_install());
        ui.set_flutter_edition(true);
        assert!(ui.get_can_install());
        let calls = std::rc::Rc::new(std::cell::Cell::new(0));
        let observed = calls.clone();
        ui.on_inspect_requested(move || observed.set(observed.get() + 1));
        ui.invoke_inspect_requested();
        assert_eq!(calls.get(), 1);
    }
}
