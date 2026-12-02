use yasomi_installer::updates::{self, Channel};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    if args.first().is_some_and(|s| s == "verify") {
        if args.len() != 3 {
            return Err("Usage: yasomi-update verify RELEASE_DIRECTORY TRUSTED_PUBLIC_KEY".into());
        }
        println!(
            "{}",
            serde_json::to_string_pretty(&updates::verify_bundle(
                std::path::Path::new(&args[1]),
                &args[2]
            )?)?
        );
        return Ok(());
    }
    if args.len() < 2 || args.len() > 3 {
        return Err("Usage: yasomi-update CURRENT_VERSION TRUSTED_PUBLIC_KEY [stable|prerelease]\nManually checks signed Installer releases; never installs or executes an asset.".into());
    }
    let channel = match args.get(2).map(String::as_str).unwrap_or("stable") {
        "stable" => Channel::Stable,
        "prerelease" => Channel::Prerelease,
        _ => return Err("Channel must be stable or prerelease".into()),
    };
    match updates::check(&args[0], channel, &args[1])? {
        Some(release) => println!("{}", serde_json::to_string_pretty(&release)?),
        None => println!("No newer release is available in this channel."),
    };
    Ok(())
}
