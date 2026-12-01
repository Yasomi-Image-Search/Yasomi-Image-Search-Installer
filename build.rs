fn main() {
    #[cfg(feature = "gui")]
    slint_build::compile("ui/setup.slint").expect("installer interface must compile");
}
