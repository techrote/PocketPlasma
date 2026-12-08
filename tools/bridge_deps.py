"""Acquire exact universal wheels for an optional offline portable serial bridge.

Python imports the original wheel ZIPs directly. No pip installation, native
extension, import of site.py, or runtime dependency download is needed.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

LOCK_PATH = Path(__file__).with_name('bridge.lock.json')
VERSIONS = {'pyserial': '3.5', 'websockets': '15.0.1'}


def lock():
    pinned = json.loads(LOCK_PATH.read_text(encoding='utf-8'))
    rows = pinned.get('packages', {})
    if pinned.get('schema') != 'pocketplasma-bridge-wheels-v1' or set(rows) != set(VERSIONS):
        raise ValueError('invalid portable bridge dependency lock')
    for name, version in VERSIONS.items():
        row = rows[name]
        filename = row.get('filename', '')
        url = urlsplit(row.get('url', ''))
        if (row.get('version') != version or not re.fullmatch(r'[a-zA-Z0-9_.-]+-none-any\.whl', filename)
                or not filename.startswith(name + '-' + version + '-')
                or url.scheme != 'https' or url.netloc != 'files.pythonhosted.org'
                or not url.path.endswith('/' + filename) or url.query or url.fragment
                or type(row.get('bytes')) is not int or not 0 < row['bytes'] <= 1024 * 1024
                or not re.fullmatch(r'[0-9a-f]{64}', row.get('sha256', ''))):
            raise ValueError('invalid portable bridge wheel: ' + name)
    return pinned


def matches(path, row):
    if path.is_symlink() or not path.is_file() or path.stat().st_size != row['bytes']:
        return False
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest() == row['sha256']


def verify(directory):
    directory = Path(directory)
    pinned = lock()
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError('portable bridge wheel directory is missing or is a symlink')
    for name, row in pinned['packages'].items():
        if not matches(directory / row['filename'], row):
            raise ValueError('portable bridge wheel differs from the source lock: ' + name)
    return pinned


def acquire(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    if directory.is_symlink():
        raise ValueError('portable bridge wheel directory must not be a symlink')
    for name, row in lock()['packages'].items():
        path = directory / row['filename']
        if matches(path, row):
            print('Cached bridge wheel:', name, flush=True)
            continue
        with urllib.request.urlopen(row['url'], timeout=30) as response:
            payload = response.read(row['bytes'] + 1)
        if len(payload) != row['bytes'] or hashlib.sha256(payload).hexdigest() != row['sha256']:
            raise ValueError('downloaded bridge wheel differs from the source lock: ' + name)
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as temporary:
            temporary.write(payload)
        try:
            os.replace(temporary.name, path)
        finally:
            Path(temporary.name).unlink(missing_ok=True)
        print('Verified bridge wheel:', name, flush=True)
    return verify(directory)


def install(directory, runtime):
    pinned = verify(directory)
    runtime = Path(runtime)
    wheels = runtime / 'wheels'
    wheels.mkdir()
    candidates = [path for path in runtime.glob('python*._pth') if re.fullmatch(r'python[0-9]+\._pth', path.name)]
    if len(candidates) != 1:
        raise ValueError('embedded Python must have one unambiguous isolated search path')
    paths = candidates[0]
    stdlib = paths.name.removesuffix('._pth') + '.zip'
    original = paths.read_bytes()
    active = [line.strip() for line in original.decode('utf-8').splitlines()
              if line.strip() and not line.lstrip().startswith('#')]
    if active != [stdlib, '.']:
        raise ValueError('unexpected embedded Python search path')
    additions = b'\r\n# Exact PocketPlasma bridge dependencies; site import remains disabled.\r\n'
    for row in pinned['packages'].values():
        shutil.copyfile(Path(directory) / row['filename'], wheels / row['filename'])
        additions += ('wheels/' + row['filename'] + '\r\n').encode('ascii')
    paths.write_bytes(original + additions)
    return pinned


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--output', required=True, type=Path)
    cli.add_argument('--verify', action='store_true')
    args = cli.parse_args()
    try:
        pinned = verify(args.output) if args.verify else acquire(args.output)
    except (OSError, ValueError, KeyError) as error:
        cli.exit(1, f'Portable bridge dependency acquisition failed: {error}\n')
    print(json.dumps({'verified': True, 'directory': str(args.output),
                      'versions': {name: row['version'] for name, row in pinned['packages'].items()}}, sort_keys=True))


if __name__ == '__main__':
    main()
