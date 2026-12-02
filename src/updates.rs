//! Optional manual update discovery. Fetches signed metadata, never executes assets.
use crate::{Result, authenticate_metadata, invalid, safe_relative};
use reqwest::{Url, blocking::Client};
use semver::Version;
use serde::{Deserialize, Serialize};
use std::{collections::HashSet, io::Read, path::Path, time::Duration};

const REPOSITORY: &str = "Yasomi-Image-Search/Yasomi-Image-Search-Installer";
const API: &str = "https://api.github.com/repos/Yasomi-Image-Search/Yasomi-Image-Search-Installer/releases?per_page=100";
const MAX_METADATA: usize = 1024 * 1024;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Channel {
    Stable,
    Prerelease,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UpdateAsset {
    pub file: String,
    pub edition: String,
    pub platform: String,
    pub architecture: String,
    pub url: String,
    pub sha256: String,
    pub bytes: u64,
    pub signing: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct UpdateRelease {
    pub schema: u32,
    pub version: String,
    pub engine_protocol: u32,
    pub channel: Channel,
    pub release_notes: String,
    pub assets: Vec<UpdateAsset>,
}

#[derive(Debug, Deserialize)]
struct GitHubRelease {
    tag_name: String,
    draft: bool,
    prerelease: bool,
}

fn release_asset_url(version: &str, file: &str) -> String {
    format!("https://github.com/{REPOSITORY}/releases/download/v{version}/{file}")
}

fn transport_url(url: &Url) -> bool {
    url.scheme() == "https"
        && url.username().is_empty()
        && url.password().is_none()
        && url.port_or_known_default() == Some(443)
        && matches!(
            url.host_str(),
            Some(
                "api.github.com"
                    | "github.com"
                    | "release-assets.githubusercontent.com"
                    | "objects.githubusercontent.com"
            )
        )
}

fn client() -> Result<Client> {
    Client::builder()
        .https_only(true)
        .user_agent("Yasomi-Installer/0.1 (+https://github.com/Yasomi-Image-Search)")
        .connect_timeout(Duration::from_secs(8))
        .timeout(Duration::from_secs(25))
        .redirect(reqwest::redirect::Policy::custom(|attempt| {
            if attempt.previous().len() >= 5 || !transport_url(attempt.url()) {
                attempt.error("Untrusted update redirect")
            } else {
                attempt.follow()
            }
        }))
        .build()
        .map_err(|_| invalid("Could not initialize update transport"))
}

fn get(client: &Client, url: &str, limit: usize) -> Result<Vec<u8>> {
    let parsed = Url::parse(url).map_err(|_| invalid("Invalid update URL"))?;
    if !transport_url(&parsed) {
        return Err(invalid(
            "Update URL is not on the authenticated release service",
        ));
    }
    let response = client
        .get(parsed)
        .header("Accept", "application/vnd.github+json")
        .header("X-GitHub-Api-Version", "2026-03-10")
        .send()
        .map_err(|_| invalid("Update request failed"))?;
    if !response.status().is_success() {
        return Err(invalid(format!(
            "Update service returned HTTP {}",
            response.status().as_u16()
        )));
    }
    if response.content_length().is_some_and(|n| n > limit as u64) {
        return Err(invalid("Update response is too large"));
    }
    let mut bytes = Vec::new();
    response.take(limit as u64 + 1).read_to_end(&mut bytes)?;
    if bytes.len() > limit {
        return Err(invalid("Update response is too large"));
    }
    Ok(bytes)
}

/// Verify structure, destination authority, semantic version and payload bounds.
pub fn verify_release(bytes: &[u8], signature: &[u8], key: &str) -> Result<UpdateRelease> {
    authenticate_metadata(bytes, signature, key)?;
    let release: UpdateRelease = serde_json::from_slice(bytes)?;
    let version =
        Version::parse(&release.version).map_err(|_| invalid("Invalid signed update version"))?;
    if release.schema != 1
        || release.engine_protocol != 1
        || release.assets.is_empty()
        || release.assets.len() > 100
        || release.release_notes.len() > 128 * 1024
        || (release.channel == Channel::Stable) != version.pre.is_empty()
    {
        return Err(invalid(
            "Unsupported or inconsistent signed update metadata",
        ));
    }
    let mut names = HashSet::new();
    for asset in &release.assets {
        let filename = safe_relative(&asset.file)?;
        if filename.components().count() != 1
            || asset.file.len() > 180
            || !asset
                .file
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || b"._+-".contains(&c))
            || !names.insert(asset.file.to_ascii_lowercase())
            || !["rust", "flutter", "mobile", "installer"].contains(&asset.edition.as_str())
            || !["windows", "linux", "android", "macos"].contains(&asset.platform.as_str())
            || !["x86_64", "aarch64", "arm64-v8a", "armeabi-v7a", "universal"]
                .contains(&asset.architecture.as_str())
            || !["unsigned", "signed", "unverified"].contains(&asset.signing.as_str())
            || asset.bytes == 0
            || asset.bytes > 2 * 1024 * 1024 * 1024
            || !hex::decode(&asset.sha256).is_ok_and(|hash| hash.len() == 32)
            || asset.url != release_asset_url(&release.version, &asset.file)
            || (asset.edition == "mobile") != (asset.platform == "android")
            || (asset.architecture == "universal" && asset.platform != "android")
            || (["arm64-v8a", "armeabi-v7a"].contains(&asset.architecture.as_str())
                && asset.platform != "android")
        {
            return Err(invalid("Unsafe or incompatible signed update asset"));
        }
    }
    Ok(release)
}

/// Verify an operator-prepared release directory before publishing or installation.
/// Every package must match its authenticated size and SHA-256; no asset executes.
pub fn verify_bundle(directory: &Path, key: &str) -> Result<UpdateRelease> {
    let read = |name: &str, limit: usize| -> Result<Vec<u8>> {
        let mut bytes = Vec::new();
        std::fs::File::open(directory.join(name))?
            .take(limit as u64 + 1)
            .read_to_end(&mut bytes)?;
        if bytes.len() > limit {
            return Err(invalid("Release metadata exceeds its size limit"));
        }
        Ok(bytes)
    };
    let release = verify_release(
        &read("update.json", MAX_METADATA)?,
        &read("update.sig", 64)?,
        key,
    )?;
    for asset in &release.assets {
        let (hash, bytes) = crate::hash_file(&directory.join(safe_relative(&asset.file)?))?;
        if bytes != asset.bytes || hash != asset.sha256.to_ascii_lowercase() {
            return Err(invalid(format!(
                "Update package integrity failed: {}",
                asset.file
            )));
        }
    }
    Ok(release)
}

fn candidates(bytes: &[u8], current: &Version, channel: Channel) -> Result<Vec<Version>> {
    let releases: Vec<GitHubRelease> = serde_json::from_slice(bytes)?;
    let mut versions: Vec<_> = releases
        .into_iter()
        .filter(|r| !r.draft)
        .filter_map(|r| {
            let version = Version::parse(r.tag_name.strip_prefix('v')?).ok()?;
            (version.cmp_precedence(current).is_gt()
                && (channel == Channel::Prerelease || (!r.prerelease && version.pre.is_empty())))
            .then_some(version)
        })
        .collect();
    versions.sort_by(|a, b| b.cmp(a));
    versions.dedup();
    Ok(versions)
}

/// Explicit opt-in; callers run this blocking operation on a worker thread.
pub fn check(current: &str, channel: Channel, trusted_key: &str) -> Result<Option<UpdateRelease>> {
    let current = Version::parse(current).map_err(|_| invalid("Invalid installed version"))?;
    if !hex::decode(trusted_key).is_ok_and(|key| key.len() == 32) {
        return Err(invalid("No valid publisher trust key is configured"));
    }
    let client = client()?;
    let listing = get(&client, API, MAX_METADATA)?;
    let Some(version) = candidates(&listing, &current, channel)?.into_iter().next() else {
        return Ok(None);
    };
    let metadata = get(
        &client,
        &release_asset_url(&version.to_string(), "update.json"),
        MAX_METADATA,
    )?;
    let signature = get(
        &client,
        &release_asset_url(&version.to_string(), "update.sig"),
        64,
    )?;
    let release = verify_release(&metadata, &signature, trusted_key)?;
    if Version::parse(&release.version).ok().as_ref() != Some(&version) {
        return Err(invalid(
            "Signed metadata does not match the selected release",
        ));
    }
    if channel == Channel::Stable && release.channel != Channel::Stable {
        return Err(invalid(
            "Prerelease metadata cannot enter the stable update channel",
        ));
    }
    Ok(Some(release))
}

#[cfg(test)]
mod tests {
    use super::*;
    use ed25519_dalek::{Signer, SigningKey};
    fn release() -> UpdateRelease {
        UpdateRelease {
            schema: 1,
            version: "0.2.0".into(),
            engine_protocol: 1,
            channel: Channel::Stable,
            release_notes: "Native improvements".into(),
            assets: vec![UpdateAsset {
                file: "yasomi.zip".into(),
                edition: "rust".into(),
                platform: "windows".into(),
                architecture: "x86_64".into(),
                url: release_asset_url("0.2.0", "yasomi.zip"),
                sha256: "ab".repeat(32),
                bytes: 100,
                signing: "unsigned".into(),
            }],
        }
    }
    fn signed(release: &UpdateRelease) -> (Vec<u8>, [u8; 64], String) {
        let key = SigningKey::from_bytes(&[19; 32]);
        let bytes = serde_json::to_vec(release).unwrap();
        let sig = key.sign(&bytes).to_bytes();
        (bytes, sig, hex::encode(key.verifying_key().as_bytes()))
    }
    #[test]
    fn signed_metadata_tampering_and_untrusted_asset_rejected() {
        let (mut bytes, sig, key) = signed(&release());
        assert!(verify_release(&bytes, &sig, &key).is_ok());
        bytes.push(b' ');
        assert!(verify_release(&bytes, &sig, &key).is_err());
        let mut r = release();
        r.assets[0].url = "https://evil.example/installer.exe".into();
        let (b, s, k) = signed(&r);
        assert!(verify_release(&b, &s, &k).is_err());
    }
    #[test]
    fn semantic_channel_selection_prevents_downgrades() {
        let listing = serde_json::json!([{"tag_name":"v0.1.0","draft":false,"prerelease":false},{"tag_name":"v0.2.0","draft":false,"prerelease":false},{"tag_name":"v0.3.0-beta.1","draft":false,"prerelease":true},{"tag_name":"v9.0.0","draft":true,"prerelease":false}]);
        let bytes = serde_json::to_vec(&listing).unwrap();
        let current = Version::parse("0.1.0").unwrap();
        assert_eq!(
            candidates(&bytes, &current, Channel::Stable).unwrap()[0].to_string(),
            "0.2.0"
        );
        assert_eq!(
            candidates(&bytes, &current, Channel::Prerelease).unwrap()[0].to_string(),
            "0.3.0-beta.1"
        );
        assert!(
            candidates(
                &bytes,
                &Version::parse("1.0.0").unwrap(),
                Channel::Prerelease
            )
            .unwrap()
            .is_empty()
        );
    }
    #[test]
    fn validates_channel_contract_and_asset_limits() {
        for mutate in [0, 1, 2, 3, 4, 5] {
            let mut r = release();
            match mutate {
                0 => r.channel = Channel::Prerelease,
                1 => r.assets[0].file = "../escape".into(),
                2 => r.assets[0].bytes = u64::MAX,
                3 => r.engine_protocol = 2,
                4 => r.assets[0].edition = "mobile".into(),
                _ => r.assets[0].architecture = "universal".into(),
            };
            let (b, s, k) = signed(&r);
            assert!(verify_release(&b, &s, &k).is_err());
        }
    }
    #[test]
    fn redirects_cannot_escape_github_https() {
        for raw in [
            "http://github.com/a",
            "https://github.com.evil.example/a",
            "https://user@github.com/a",
            "https://127.0.0.1/a",
        ] {
            assert!(!transport_url(&Url::parse(raw).unwrap()));
        }
        assert!(transport_url(
            &Url::parse("https://release-assets.githubusercontent.com/a").unwrap()
        ));
    }

    #[test]
    fn build_metadata_does_not_create_a_newer_semantic_release() {
        let listing =
            serde_json::json!([{"tag_name":"v0.1.0+build.2","draft":false,"prerelease":false}]);
        assert!(
            candidates(
                &serde_json::to_vec(&listing).unwrap(),
                &Version::parse("0.1.0+build.1").unwrap(),
                Channel::Stable
            )
            .unwrap()
            .is_empty()
        );
    }

    #[test]
    fn signed_package_bundle_rejects_modified_package_bytes() {
        let temp = tempfile::tempdir().unwrap();
        let package = temp.path().join("yasomi.zip");
        std::fs::write(&package, b"verified package").unwrap();
        let mut release = release();
        let (hash, bytes) = crate::hash_file(&package).unwrap();
        release.assets[0].sha256 = hash;
        release.assets[0].bytes = bytes;
        let (bytes, signature, key) = signed(&release);
        std::fs::write(temp.path().join("update.json"), bytes).unwrap();
        std::fs::write(temp.path().join("update.sig"), signature).unwrap();
        assert!(verify_bundle(temp.path(), &key).is_ok());
        std::fs::write(package, b"corrupt package").unwrap();
        assert!(verify_bundle(temp.path(), &key).is_err());
    }

    #[test]
    fn signed_assets_cannot_collide_on_case_insensitive_filesystems() {
        let mut r = release();
        let mut duplicate = r.assets[0].clone();
        duplicate.file = "YASOMI.ZIP".into();
        duplicate.url = release_asset_url(&r.version, &duplicate.file);
        r.assets.push(duplicate);
        let (bytes, signature, key) = signed(&r);
        assert!(verify_release(&bytes, &signature, &key).is_err());
    }
}
