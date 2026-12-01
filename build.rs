fn main() {
    println!("cargo:rerun-if-env-changed=YASOMI_RELEASE_PUBLIC_KEY");
    if let Ok(key) = std::env::var("YASOMI_RELEASE_PUBLIC_KEY") {
        assert!(
            key.len() == 64 && key.bytes().all(|c| c.is_ascii_hexdigit()),
            "YASOMI_RELEASE_PUBLIC_KEY must contain a 32-byte hexadecimal Ed25519 public key"
        );
    }
    #[cfg(feature = "gui")]
    slint_build::compile("ui/setup.slint").expect("installer interface must compile");
}
