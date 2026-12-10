"""Describe actual APK signing state independently of publisher provisioning."""
import pathlib
import zipfile


def signature_entries(path: pathlib.Path):
    with zipfile.ZipFile(path) as archive:
        return [name for name in archive.namelist() if name.upper().startswith('META-INF/') and name.upper().endswith(('.RSA', '.DSA', '.EC', '.SF'))]


def apk_signing_block_present(path: pathlib.Path):
    with zipfile.ZipFile(path) as archive, path.open('rb') as stream:
        offset = archive.start_dir
        if offset < 16:
            return False
        stream.seek(offset - 16)
        return stream.read(16) == b'APK Sig Block 42'


def apk_state(path: pathlib.Path, verified: bool, diagnostic: str):
    if verified:
        return 'debug-signed' if 'CN=Android Debug' in diagnostic else 'signed'
    if signature_entries(path) or apk_signing_block_present(path):
        return 'invalid-signature'
    return 'unsigned'
