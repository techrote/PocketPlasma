"""Acquire or verify the optional, unchanged, pinned ASCIIomium Windows donor."""
import argparse
import hashlib
import json
import os
import shutil
import stat
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

try:
    from tools.verify_package import valid_name
except ModuleNotFoundError:
    from verify_package import valid_name

LOCK_PATH = Path(__file__).with_name('asciiomium.lock.json')
MAX_FILES = 512
MAX_BYTES = 768 * 1024 * 1024


def lock():
    data = json.loads(LOCK_PATH.read_text(encoding='utf-8'))
    if data.get('schema') != 'pocketplasma-asciiomium-v1' or data.get('repository') != 'techrote/ASCIIomium':
        raise ValueError('invalid ASCIIomium donor lock')
    return data


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _metadata(read, pinned):
    hashes = {
        'SHA256SUMS.json': 'manifest_sha256',
        'PROVENANCE.json': 'provenance_sha256',
        'verify_package.py': 'verifier_sha256',
    }
    for name, key in hashes.items():
        if hashlib.sha256(read(name)).hexdigest() != pinned[key]:
            raise ValueError('ASCIIomium metadata differs from the donor lock: ' + name)
    manifest = json.loads(read('SHA256SUMS.json'))
    provenance = json.loads(read('PROVENANCE.json'))
    if (manifest.get('schema') != 'asciiomium-package-manifest-v1'
            or provenance.get('schema') != 'asciiomium-package-provenance-v1'
            or provenance.get('source', {}).get('revision') != pinned['source_revision']
            or provenance['source'].get('tree') != pinned['source_tree']
            or provenance['source'].get('dirty') is not False):
        raise ValueError('ASCIIomium donor source identity mismatch')
    files = manifest['files']
    if not isinstance(files, dict) or not files or len(files) >= MAX_FILES:
        raise ValueError('unexpected ASCIIomium inventory')
    return files


def verify(directory):
    directory = Path(directory)
    pinned = lock()
    files = _metadata(lambda name: (directory / name).read_bytes(), pinned)
    actual = set()
    for path in directory.rglob('*'):
        info = path.lstat()
        if path.is_symlink() or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise ValueError('ASCIIomium donor contains a link/reparse point')
        if path.is_file():
            name = path.relative_to(directory).as_posix()
            if not valid_name(name):
                raise ValueError('unsafe ASCIIomium donor filename')
            actual.add(name)
            if name != 'SHA256SUMS.json':
                if name not in files or info.st_size != files[name]['bytes'] or digest(path) != files[name]['sha256']:
                    raise ValueError('ASCIIomium donor file mismatch: ' + name)
    if actual != set(files) | {'SHA256SUMS.json'}:
        raise ValueError('ASCIIomium donor has missing or extra files')
    return pinned


def _extract_inner(archive_path, destination, pinned):
    if archive_path.stat().st_size != pinned['package_bytes'] or digest(archive_path) != pinned['package_sha256']:
        raise ValueError('ASCIIomium package differs from the donor lock')
    with zipfile.ZipFile(archive_path) as archive:
        members = archive.infolist()
        if len(members) > MAX_FILES or sum(member.file_size for member in members) > MAX_BYTES:
            raise ValueError('unexpected ASCIIomium donor size')
        names = set()
        for member in members:
            mode = member.external_attr >> 16
            if (not valid_name(member.filename) or member.is_dir() or member.filename.casefold() in names
                    or stat.S_ISLNK(mode) or stat.S_IFMT(mode) not in (0, stat.S_IFREG)):
                raise ValueError('unsafe ASCIIomium archive member')
            names.add(member.filename.casefold())
        files = _metadata(archive.read, pinned)
        if {member.filename for member in members} != set(files) | {'SHA256SUMS.json'}:
            raise ValueError('ASCIIomium archive has missing or extra files')
        for member in members:
            path = destination / member.filename
            path.parent.mkdir(parents=True, exist_ok=True)
            checksum = hashlib.sha256()
            with archive.open(member) as src, path.open('xb') as dst:
                for block in iter(lambda: src.read(1024 * 1024), b''):
                    checksum.update(block)
                    dst.write(block)
            if member.filename != 'SHA256SUMS.json':
                row = files[member.filename]
                if member.file_size != row['bytes'] or checksum.hexdigest() != row['sha256']:
                    raise ValueError('ASCIIomium extracted payload mismatch: ' + member.filename)


def install(source, destination):
    """Install only a locked donor directory, inner package, or Actions ZIP."""
    source = Path(source).resolve()
    destination = Path(destination)
    if destination.exists():
        raise ValueError('ASCIIomium destination must not already exist')
    pinned = lock()
    if source.is_dir():
        verify(source)
        shutil.copytree(source, destination)
        verify(destination)
        return pinned
    actual = digest(source)
    if actual == pinned['package_sha256']:
        _extract_inner(source, destination, pinned)
    elif actual == pinned['artifact_sha256'] and source.stat().st_size == pinned['artifact_bytes']:
        with tempfile.TemporaryDirectory(prefix='asciiomium-inner-') as tmp:
            inner = Path(tmp) / pinned['package_name']
            with zipfile.ZipFile(source) as artifact:
                member = artifact.getinfo(pinned['package_name'])
                if member.file_size != pinned['package_bytes']:
                    raise ValueError('unexpected inner ASCIIomium package size')
                with artifact.open(member) as src, inner.open('wb') as dst:
                    shutil.copyfileobj(src, dst, 1024 * 1024)
            _extract_inner(inner, destination, pinned)
    else:
        raise ValueError('ASCIIomium input is not the locked package or Actions artifact')
    return pinned


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


def download(path, pinned):
    # A token, if provided by the workflow, is sent only to api.github.com.
    # Open the signed storage redirect with a fresh request and no credentials.
    api = f"https://api.github.com/repos/{pinned['repository']}/actions/artifacts/{pinned['artifact_id']}/zip"
    headers = {'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'}
    token = os.environ.get('GH_TOKEN')
    if token:
        headers['Authorization'] = 'Bearer ' + token
    opener = urllib.request.build_opener(NoRedirect)
    try:
        response = opener.open(urllib.request.Request(api, headers=headers), timeout=30)
    except urllib.error.HTTPError as error:
        if error.code not in (301, 302, 303, 307, 308):
            raise ValueError(f'Cannot acquire the pinned donor artifact (HTTP {error.code}); use an authorized GH_TOKEN or supply --archive.') from None
        location = error.headers.get('Location', '')
        if urlsplit(location).scheme != 'https':
            raise ValueError('unexpected artifact download redirect')
        response = urllib.request.urlopen(location, timeout=30)
    with response, Path(path).open('wb') as target:
        count = 0
        checksum = hashlib.sha256()
        for block in iter(lambda: response.read(1024 * 1024), b''):
            count += len(block)
            if count > pinned['artifact_bytes']:
                raise ValueError('downloaded donor exceeds the locked artifact size')
            checksum.update(block)
            target.write(block)
    if count != pinned['artifact_bytes'] or checksum.hexdigest() != pinned['artifact_sha256']:
        raise ValueError('downloaded donor artifact digest mismatch')


def acquire(output, archive=None):
    output = Path(output)
    if output.exists():
        verify(output)
        return
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.' + output.name + '-', dir=output.parent) as tmp:
        temporary = Path(tmp)
        source = Path(archive) if archive else temporary / 'artifact.zip'
        if archive is None:
            download(source, lock())
        replacement = temporary / 'donor'
        install(source, replacement)
        replacement.rename(output)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--output', type=Path, required=True)
    cli.add_argument('--archive', type=Path, help='Previously downloaded pinned package or Actions artifact')
    cli.add_argument('--verify', action='store_true', help='Verify an existing donor directory without network access')
    args = cli.parse_args()
    try:
        if args.verify:
            verify(args.output)
        else:
            acquire(args.output, args.archive)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        cli.exit(1, f'ASCIIomium acquisition failed: {exc}\n')
    print(json.dumps({'verified': True, 'directory': str(args.output), 'source': lock()['source_revision']}, sort_keys=True))


if __name__ == '__main__':
    main()
