//! Signed, offline, per-user installation without elevation; optional signed
//! update discovery fetches metadata and never executes a release asset.
pub mod platform;
#[cfg(feature = "updates")]
pub mod updates;
#[cfg(windows)]
mod windows_shortcuts;
use ed25519_dalek::{Signature, VerifyingKey};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{
    collections::HashSet,
    fs,
    io::{Read, Write},
    path::{Component, Path, PathBuf},
};

const RECEIPT: &str = "yasomi-install.json";
const MAX_MANIFEST: u64 = 4 * 1024 * 1024;
const MAX_FILE: u64 = 2 * 1024 * 1024 * 1024;
const MAX_TOTAL: u64 = 16 * 1024 * 1024 * 1024;

#[derive(Debug, thiserror::Error)]
pub enum Error {
    #[error("{0}")]
    Invalid(String),
    #[error(transparent)]
    Io(#[from] std::io::Error),
    #[error(transparent)]
    Json(#[from] serde_json::Error),
}
pub type Result<T> = std::result::Result<T, Error>;
fn invalid(message: impl Into<String>) -> Error {
    Error::Invalid(message.into())
}

fn read_bounded(path: &Path, limit: u64) -> Result<Vec<u8>> {
    let mut bytes = Vec::new();
    fs::File::open(path)?
        .take(limit + 1)
        .read_to_end(&mut bytes)?;
    if bytes.len() as u64 > limit {
        return Err(invalid("Metadata file exceeds its size limit"));
    }
    Ok(bytes)
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FileEntry {
    pub path: String,
    pub sha256: String,
    pub bytes: u64,
    pub edition: String,
    pub executable: bool,
}
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Manifest {
    pub schema: u32,
    pub version: String,
    pub platform: String,
    pub architecture: String,
    pub files: Vec<FileEntry>,
}
#[derive(Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Receipt {
    pub application: String,
    pub version: String,
    pub files: Vec<String>,
}

pub fn safe_relative(value: &str) -> Result<PathBuf> {
    if value.is_empty() || value.contains(['\\', ':']) || value.ends_with(['.', ' ']) {
        return Err(invalid("Unsafe package path"));
    }
    let path = Path::new(value);
    if path
        .components()
        .any(|c| !matches!(c, Component::Normal(_)))
    {
        return Err(invalid("Package paths must be relative, without traversal"));
    }
    for part in value.split('/') {
        let stem = part.split('.').next().unwrap_or("").to_ascii_uppercase();
        if part.is_empty()
            || part == "."
            || part.chars().any(char::is_control)
            || part.ends_with(['.', ' '])
            || [
                "CON", "PRN", "AUX", "NUL", "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7",
                "COM8", "COM9", "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8",
                "LPT9",
            ]
            .contains(&stem.as_str())
            || part.contains(['<', '>', '"', '|', '?', '*'])
        {
            return Err(invalid("Unsafe Windows package path"));
        }
    }
    Ok(path.to_path_buf())
}

pub fn hash_file(path: &Path) -> Result<(String, u64)> {
    let metadata = fs::symlink_metadata(path)?;
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        if metadata.file_attributes() & 0x400 != 0 {
            return Err(invalid("Package files must not be reparse points"));
        }
    }
    if !metadata.file_type().is_file() || metadata.len() > MAX_FILE {
        return Err(invalid("Package file must be regular and at most 2 GiB"));
    }
    let mut source = fs::File::open(path)?;
    let mut hash = Sha256::new();
    let mut buffer = [0; 65536];
    let mut bytes = 0;
    loop {
        let read = source.read(&mut buffer)?;
        if read == 0 {
            break;
        }
        bytes += read as u64;
        if bytes > MAX_FILE {
            return Err(invalid("File too large"));
        }
        hash.update(&buffer[..read]);
    }
    Ok((hex::encode(hash.finalize()), bytes))
}

/// Verify exact manifest bytes before deserialization. Trust anchor must come from
/// an independently authenticated release channel, never the package itself.
pub fn verified_manifest(path: &Path, signature: &Path, trusted_key: &str) -> Result<Manifest> {
    if fs::metadata(path)?.len() > MAX_MANIFEST {
        return Err(invalid("Manifest too large"));
    }
    let bytes = read_bounded(path, MAX_MANIFEST)?;
    authenticate_metadata(&bytes, &read_bounded(signature, 64)?, trusted_key)?;
    let manifest: Manifest = serde_json::from_slice(&bytes)?;
    validate_manifest(&manifest)?;
    Ok(manifest)
}

/// Authenticates exact metadata bytes; never deserialize before signature checking.
pub fn authenticate_metadata(bytes: &[u8], signature: &[u8], trusted_key: &str) -> Result<()> {
    if bytes.len() as u64 > MAX_MANIFEST {
        return Err(invalid("Metadata too large"));
    }
    let key_bytes: [u8; 32] = hex::decode(trusted_key.trim())
        .map_err(|_| invalid("Public key must be hexadecimal"))?
        .try_into()
        .map_err(|_| invalid("Public key must be 32 bytes"))?;
    let key = VerifyingKey::from_bytes(&key_bytes).map_err(|_| invalid("Invalid public key"))?;
    let sig =
        Signature::from_slice(signature).map_err(|_| invalid("Signature must be 64 raw bytes"))?;
    key.verify_strict(bytes, &sig)
        .map_err(|_| invalid("Manifest signature rejected"))?;
    Ok(())
}

pub fn validate_manifest(manifest: &Manifest) -> Result<()> {
    if semver::Version::parse(&manifest.version).is_err() {
        return Err(invalid("Release version must use semantic versioning"));
    }
    if manifest
        .files
        .iter()
        .try_fold(0_u64, |total, file| total.checked_add(file.bytes))
        .is_none_or(|total| total > MAX_TOTAL)
    {
        return Err(invalid("Package exceeds the 16 GiB total size limit"));
    }
    if manifest.schema != 1
        || manifest.files.is_empty()
        || manifest.files.len() > 20000
        || manifest.version.is_empty()
        || !manifest
            .version
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || b".-+".contains(&c))
    {
        return Err(invalid("Invalid manifest schema, version or file count"));
    }
    let mut paths = HashSet::new();
    for file in &manifest.files {
        safe_relative(&file.path)?;
        let lower = file.path.to_ascii_lowercase();
        if lower
            .split('/')
            .any(|part| matches!(part, ".git" | ".aws" | ".env" | "id_rsa" | "id_ed25519"))
            || [".key", ".pem", ".p12", ".pfx", ".jks", ".keystore"]
                .iter()
                .any(|extension| lower.ends_with(extension))
        {
            return Err(invalid(
                "Signing material or credential files must not be included in packages",
            ));
        }
        if file.path.eq_ignore_ascii_case(RECEIPT)
            || !paths.insert(file.path.to_ascii_lowercase())
            || file.bytes > MAX_FILE
            || hex::decode(&file.sha256).map_or(true, |v| v.len() != 32)
            || !["rust", "flutter"].contains(&file.edition.as_str())
        {
            return Err(invalid("Invalid or conflicting manifest entry"));
        }
    }
    Ok(())
}

fn no_links(root: &Path, relative: &Path) -> Result<()> {
    let mut current = root.to_path_buf();
    for part in relative.components() {
        current.push(part);
        let meta = fs::symlink_metadata(&current)?;
        if meta.file_type().is_symlink() {
            return Err(invalid("Symbolic links are prohibited in packages"));
        }
        #[cfg(windows)]
        {
            use std::os::windows::fs::MetadataExt;
            if meta.file_attributes() & 0x400 != 0 {
                return Err(invalid("Windows reparse points are prohibited"));
            }
        }
    }
    Ok(())
}

pub fn installed(target: &Path) -> Result<Option<Receipt>> {
    if !target.exists() {
        return Ok(None);
    }
    let metadata = fs::symlink_metadata(target)?;
    if !metadata.is_dir() || metadata.file_type().is_symlink() {
        return Err(invalid("Installation target is not a regular directory"));
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        if metadata.file_attributes() & 0x400 != 0 {
            return Err(invalid("Installation target is a reparse point"));
        }
    }
    let receipt: Receipt =
        serde_json::from_slice(&read_bounded(&target.join(RECEIPT), MAX_MANIFEST).map_err(
            |_| invalid("Existing directory is not a Yasomi installation; choose a new directory"),
        )?)?;
    if receipt.application != "org.yasomi.image-search" {
        return Err(invalid("Unrecognized installation receipt"));
    }
    for path in &receipt.files {
        safe_relative(path)?;
    }
    Ok(Some(receipt))
}

/// Stages and verifies all selected files, then swaps directories on the same
/// volume. The old installation remains available if staging or activation fails.
pub fn install(
    manifest: &Manifest,
    source: &Path,
    target: &Path,
    editions: &[&str],
    mut progress: impl FnMut(usize, usize),
) -> Result<()> {
    validate_manifest(manifest)?;
    if manifest.platform != std::env::consts::OS || manifest.architecture != std::env::consts::ARCH
    {
        return Err(invalid(
            "Package does not match this operating system and architecture",
        ));
    }
    let previous = installed(target)?;
    let source = fs::canonicalize(source)?;
    let target_name = target
        .file_name()
        .ok_or_else(|| invalid("Choose a dedicated installation directory"))?
        .to_string_lossy();
    let parent = target
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .ok_or_else(|| invalid("Installation directory must have a parent"))?;
    fs::create_dir_all(parent)?;
    let parent = fs::canonicalize(parent)?;
    let target = parent.join(target_name.as_ref());
    if source.starts_with(&target) || target.starts_with(&source) {
        return Err(invalid(
            "Package and installation directories must be separate",
        ));
    }
    let stage = parent.join(format!(".{target_name}-stage"));
    let mut backup = parent.join(format!(".{target_name}-backup"));
    for index in 1..=1000 {
        if !backup.exists() {
            break;
        }
        backup = parent.join(format!(".{target_name}-backup-{index}"));
    }
    if stage.exists() || backup.exists() {
        return Err(invalid(
            "An interrupted staging directory or too many retained backups exist. Inspect them before retrying",
        ));
    }
    let files: Vec<_> = manifest
        .files
        .iter()
        .filter(|f| editions.contains(&f.edition.as_str()))
        .collect();
    if files.is_empty() {
        return Err(invalid("No files match the selected editions"));
    }
    for edition in editions {
        if !files.iter().any(|f| &f.edition == edition) {
            return Err(invalid(format!("Package does not contain {edition}")));
        }
    }
    fs::create_dir(&stage)?;
    let result = (|| {
        for (index, entry) in files.iter().enumerate() {
            let relative = safe_relative(&entry.path)?;
            no_links(&source, &relative)?;
            let destination = stage.join(&relative);
            fs::create_dir_all(
                destination
                    .parent()
                    .ok_or_else(|| invalid("Invalid path"))?,
            )?;
            let mut input = fs::File::open(source.join(&relative))?.take(entry.bytes + 1);
            let mut output = fs::OpenOptions::new()
                .create_new(true)
                .write(true)
                .open(&destination)?;
            std::io::copy(&mut input, &mut output)?;
            output.flush()?;
            output.sync_all()?;
            let (digest, bytes) = hash_file(&destination)?;
            if digest != entry.sha256.to_ascii_lowercase() || bytes != entry.bytes {
                return Err(invalid(format!(
                    "Integrity verification failed: {}",
                    entry.path
                )));
            }
            #[cfg(unix)]
            if entry.executable {
                use std::os::unix::fs::PermissionsExt;
                fs::set_permissions(&destination, fs::Permissions::from_mode(0o755))?;
            }
            progress(index + 1, files.len());
        }
        let receipt = Receipt {
            application: "org.yasomi.image-search".into(),
            version: manifest.version.clone(),
            files: files.iter().map(|f| f.path.clone()).collect(),
        };
        fs::write(stage.join(RECEIPT), serde_json::to_vec_pretty(&receipt)?)?;
        Ok(())
    })();
    if let Err(error) = result {
        let _ = fs::remove_dir_all(&stage);
        return Err(error);
    }
    let unchanged = installed(&target).and_then(|current| {
        if current == previous {
            Ok(())
        } else {
            Err(invalid("Installation changed during staging; retry"))
        }
    });
    if let Err(error) = unchanged {
        let _ = fs::remove_dir_all(&stage);
        return Err(error);
    }
    let upgrading = previous.is_some();
    if upgrading {
        fs::rename(&target, &backup)?;
    }
    if let Err(error) = fs::rename(&stage, &target) {
        if upgrading {
            fs::rename(&backup, &target)?;
        }
        return Err(error.into());
    }
    // Keep previous version for deliberate recovery; never recursively delete an
    // existing installation or its unexpected user files during an upgrade.
    Ok(())
}

/// Remove only receipt-owned application files. A nonempty directory containing
/// user data is intentionally retained.
pub fn uninstall(target: &Path) -> Result<()> {
    let receipt = installed(target)?.ok_or_else(|| invalid("No Yasomi installation found"))?;
    for path in &receipt.files {
        let relative = safe_relative(path)?;
        if target.join(&relative).exists() {
            no_links(target, &relative)?;
        }
    }
    for path in &receipt.files {
        let file = target.join(safe_relative(path)?);
        if file.exists() {
            fs::remove_file(file)?;
        }
    }
    fs::remove_file(target.join(RECEIPT))?;
    // Visit only directories implied by tracked paths. Never walk untracked user
    // directories or junctions, even if they happen to be empty.
    let mut directories = HashSet::new();
    for file in &receipt.files {
        let relative = safe_relative(file)?;
        let mut parent = relative.parent();
        while let Some(path) = parent.filter(|p| !p.as_os_str().is_empty()) {
            directories.insert(path.to_path_buf());
            parent = path.parent();
        }
    }
    let mut directories: Vec<_> = directories.into_iter().collect();
    directories.sort_by_key(|path| std::cmp::Reverse(path.components().count()));
    for relative in directories {
        if target.join(&relative).exists() {
            no_links(target, &relative)?;
            let _ = fs::remove_dir(target.join(relative));
        }
    }
    let _ = fs::remove_dir(target);
    Ok(())
}
