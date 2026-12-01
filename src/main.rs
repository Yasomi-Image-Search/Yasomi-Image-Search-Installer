use slint::ComponentHandle;
use std::path::PathBuf;
use yasomi_installer::{install, installed, uninstall, verified_manifest};
slint::include_modules!();

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let ui = SetupWindow::new()?;
    ui.set_windows_shortcuts(cfg!(windows));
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
                    if warnings.is_empty() { "Installation complete. Preferences outside the application directory were preserved.".to_string() }
                    else { format!("Installed successfully. Optional actions need attention: {}", warnings.join("; ")) }
                }
                Err(error) => format!("Installation stopped: {error}"),
            };
            let _ = weak.upgrade_in_event_loop(move |ui| {
                ui.set_busy(false);
                ui.set_status(message.into());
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
                ui.set_status(message.into());
            });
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
            let message = match uninstall(&destination) {
                Ok(()) => {
                    "Application files removed. Untracked data and preferences were preserved."
                        .into()
                }
                Err(error) => format!("Uninstall stopped: {error}"),
            };
            let _ = weak.upgrade_in_event_loop(move |ui| {
                ui.set_busy(false);
                ui.set_status(message.into());
            });
        });
    });
    if std::env::args().any(|arg| arg == "--smoke-test") {
        let weak = ui.as_weak();
        slint::Timer::single_shot(std::time::Duration::from_millis(500), move || {
            if let Some(ui) = weak.upgrade() {
                let _ = ui.hide();
            }
        });
    }
    ui.run()?;
    Ok(())
}
