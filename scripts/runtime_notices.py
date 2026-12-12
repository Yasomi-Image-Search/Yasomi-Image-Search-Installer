"""Read exact retained Android runtime inputs without executing their contents."""
import gzip
import hashlib
import io
import pathlib
import re
import xml.etree.ElementTree as ET
import zipfile

MAX_TEXT = 8 * 1024 * 1024
MAX_TOTAL_TEXT = 64 * 1024 * 1024


def retained_file(root, reference):
    relative = pathlib.PurePosixPath(reference['path'])
    if relative.is_absolute() or '..' in relative.parts or '\\' in reference['path'] or ':' in reference['path']:
        raise ValueError('Unsafe retained runtime path')
    path = root.joinpath(*relative.parts)
    if not path.resolve().is_relative_to(root.resolve()) or any(parent.is_symlink() for parent in (path, *path.parents)) or not path.is_file():
        raise ValueError('Retained runtime input must be a scoped regular file')
    if path.stat().st_size != reference['bytes'] or path.stat().st_size > 512 * 1024 * 1024:
        raise ValueError('Retained runtime input size mismatch')
    with path.open('rb') as stream:
        actual = hashlib.file_digest(stream, 'sha256').hexdigest()
    if not re.fullmatch(r'[0-9a-f]{64}', reference['sha256']) or actual != reference['sha256']:
        raise ValueError('Retained runtime input checksum mismatch')
    return path


def text_bytes(data):
    if data.startswith(b'\x1f\x8b'):
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
            data = stream.read(MAX_TEXT + 1)
    if len(data) > MAX_TEXT:
        raise ValueError('Runtime notice text exceeds the bound')
    text = data.decode('utf-8-sig')
    if not text.strip() or '\x00' in text:
        raise ValueError('Runtime notice is empty or not text')
    return data


def archive_notices(path):
    found = []
    total_text = 0

    def scan(stream, prefix='', depth=0):
        nonlocal total_text
        with zipfile.ZipFile(stream) as archive:
            entries = archive.infolist()
            if len(entries) > 100_000 or sum(entry.file_size for entry in entries) > 2 * 1024**3:
                raise ValueError('Runtime archive exceeds inspection bounds')
            for entry in entries:
                name = pathlib.PurePosixPath(entry.filename)
                if name.is_absolute() or '..' in name.parts or '\\' in entry.filename or ':' in entry.filename:
                    raise ValueError('Unsafe runtime archive entry')
                if entry.is_dir():
                    continue
                identity = prefix + entry.filename
                notice_directory = any(part.upper() in ('LICENSE', 'LICENSES', 'LICENCE', 'LICENCES', 'NOTICES') for part in name.parts[:-1])
                if notice_directory or name.name.upper().startswith(('LICENSE', 'LICENCE', 'NOTICE', 'COPYING', 'COPYRIGHT')):
                    if entry.file_size > MAX_TEXT:
                        raise ValueError('Runtime notice entry exceeds the bound')
                    data = text_bytes(archive.read(entry))
                    total_text += len(data)
                    if total_text > MAX_TOTAL_TEXT:
                        raise ValueError('Aggregate runtime notice text exceeds the bound')
                    found.append((identity, data))
                elif depth < 1 and name.suffix == '.jar':
                    if entry.file_size > 256 * 1024**2:
                        raise ValueError('Nested runtime archive exceeds the bound')
                    scan(io.BytesIO(archive.read(entry)), identity + '!/', depth + 1)
    scan(path)
    return found


def pom_root(path):
    with path.open('rb') as stream:
        data = stream.read(2 * 1024**2 + 1)
    if len(data) > 2 * 1024**2:
        raise ValueError('Unsafe or excessively large runtime POM')
    try:
        text = data.decode('utf-8-sig')
    except UnicodeError as error:
        raise ValueError('Runtime POM must be reviewed UTF-8 XML') from error
    declaration = re.match(r'\s*<\?xml\s+[^?]*encoding\s*=\s*[\"\x27]([^\"\x27]+)', text, re.I)
    if '\x00' in text or (declaration and declaration[1].upper().replace('-', '') not in ('UTF8', 'ASCII', 'USASCII')):
        raise ValueError('Runtime POM must be reviewed UTF-8 XML')
    if '<!DOCTYPE' in text.upper() or '<!ENTITY' in text.upper():
        raise ValueError('Unsafe runtime POM DTD or entity declaration')
    return ET.fromstring(text)


def pom_parent(path):
    parent = pom_root(path).find('{*}parent')
    if parent is None:
        return None
    result = {key: (parent.findtext('{*}' + key) or '').strip() for key in ('groupId', 'artifactId', 'version')}
    if not all(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', value) for value in result.values()):
        raise ValueError('Parent POM identity is incomplete or requires unresolved properties')
    return result


def pom_licenses(path):
    root = pom_root(path)
    return [{'name': (license.findtext('{*}name') or '').strip(),
             'url': (license.findtext('{*}url') or '').strip()}
            for license in root.findall('{*}licenses/{*}license')]
