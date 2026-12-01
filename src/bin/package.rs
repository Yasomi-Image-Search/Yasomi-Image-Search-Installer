use std::{
    fs,
    path::{Path, PathBuf},
};
use yasomi_installer::{FileEntry, Manifest, hash_file, safe_relative};

fn walk(
    root: &Path,
    path: &Path,
    files: &mut Vec<FileEntry>,
    edition: &str,
) -> Result<(), Box<dyn std::error::Error>> {
    for item in fs::read_dir(path)? {
        let item = item?;
        let kind = item.file_type()?;
        #[cfg(windows)]
        {
            use std::os::windows::fs::MetadataExt;
            if fs::symlink_metadata(item.path())?.file_attributes() & 0x400 != 0 {
                return Err("Package must not contain Windows reparse points".into());
            }
        }
        if kind.is_symlink() {
            return Err("Package must not contain links".into());
        }
        if kind.is_dir() {
            walk(root, &item.path(), files, edition)?;
        } else if kind.is_file() {
            let relative = item
                .path()
                .strip_prefix(root)?
                .to_string_lossy()
                .replace('\\', "/");
            safe_relative(&relative)?;
            let (sha256, bytes) = hash_file(&item.path())?;
            files.push(FileEntry {
                path: relative,
                sha256,
                bytes,
                edition: edition.into(),
                executable: item.path().extension().is_some_and(|e| e == "exe")
                    || item.path().extension().is_none(),
            });
        }
    }
    Ok(())
}
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<_> = std::env::args().collect();
    if args.len() != 6 {
        return Err("Usage: yasomi-package PAYLOAD VERSION PLATFORM ARCH OUTPUT_MANIFEST\nPAYLOAD contains rust/ and/or flutter/ native build outputs. Signing is a separate offline step.".into());
    }
    let root = PathBuf::from(&args[1]);
    let mut files = Vec::new();
    for edition in ["rust", "flutter"] {
        if root.join(edition).exists() {
            walk(&root, &root.join(edition), &mut files, edition)?;
        }
    }
    files.sort_by(|a, b| a.path.cmp(&b.path));
    let manifest = Manifest {
        schema: 1,
        version: args[2].clone(),
        platform: args[3].clone(),
        architecture: args[4].clone(),
        files,
    };
    yasomi_installer::validate_manifest(&manifest)?;
    fs::write(&args[5], serde_json::to_vec_pretty(&manifest)?)?;
    println!(
        "Wrote {} entries to {} (unsigned; do not distribute as authenticated metadata)",
        manifest.files.len(),
        args[5]
    );
    Ok(())
}
