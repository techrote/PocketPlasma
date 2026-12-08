"""Verify an extracted PocketPlasma evaluator or its ZIP without extra packages.

The manifest detects corruption and unintended changes. Authenticate the outer
ZIP's SHA256 and source commit against the published build before trusting it.
"""
import argparse
import hashlib
import json
import re
import stat
import zipfile
from pathlib import Path, PurePosixPath

SCHEMA = 'pocketplasma-package-v1'
MANIFEST = 'MANIFEST.json'
RESERVED = {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}
MAX_FILE_BYTES = 512 * 1024 * 1024
MAX_TOTAL_BYTES = 1024 * 1024 * 1024


def valid_name(name):
    if not isinstance(name, str):
        return False
    path = PurePosixPath(name)
    return (isinstance(name, str) and name and not re.search(r'[\\:<>"|?*\x00-\x1f\x7f]', name)
            and not path.is_absolute() and str(path) == name
            and all(part not in ('.', '..') and part.rstrip(' .') == part
                    and part.split('.')[0].upper() not in RESERVED for part in path.parts))


def _validate(read, measure, names, expected_source=None):
    try:
        manifest = json.loads(read(MANIFEST))
        build = json.loads(read('BUILD.json'))
    except (KeyError, OSError, ValueError) as exc:
        raise ValueError('missing or invalid package metadata') from exc
    files = manifest.get('files') if isinstance(manifest, dict) else None
    if not isinstance(manifest, dict) or manifest.get('schema') != SCHEMA or not isinstance(files, dict):
        raise ValueError('invalid package manifest')
    source = build.get('source') if isinstance(build, dict) else None
    if not isinstance(source, str) or not re.fullmatch(r'[0-9a-f]{40}', source):
        raise ValueError('package has no full source commit')
    if expected_source is not None and source != expected_source:
        raise ValueError(f'package source mismatch: expected {expected_source}, got {source}')
    if set(names) != set(files) | {MANIFEST}:
        raise ValueError('package file list differs from the manifest')
    for name, row in files.items():
        if not valid_name(name) or not isinstance(row, dict):
            raise ValueError('unsafe package manifest entry')
        if (type(row.get('bytes')) is not int or row != measure(name)):
            raise ValueError('package content mismatch: ' + name)
    donor = build.get('asciiomium')
    if donor is not None:
        pinned = json.loads(read('source/tools/asciiomium.lock.json'))
        if donor != pinned or json.loads(read('ASCIIOMIUM.json')) != pinned:
            raise ValueError('ASCIIomium identity differs from the source lock')
        payload = read('asciiomium/SHA256SUMS.json')
        if hashlib.sha256(payload).hexdigest() != pinned['manifest_sha256']:
            raise ValueError('ASCIIomium manifest differs from the source lock')
        donor_files = json.loads(payload)['files']
        names = {name.removeprefix('asciiomium/') for name in files if name.startswith('asciiomium/')}
        if names != set(donor_files) | {'SHA256SUMS.json'}:
            raise ValueError('ASCIIomium inventory is incomplete or altered')
        for name, row in donor_files.items():
            if files['asciiomium/' + name] != row:
                raise ValueError('ASCIIomium payload differs from its locked manifest: ' + name)
    bridge = build.get('bridge')
    if bridge is not None:
        pinned = json.loads(read('source/tools/bridge.lock.json'))
        if bridge != pinned or pinned.get('schema') != 'pocketplasma-bridge-wheels-v1':
            raise ValueError('portable bridge identity differs from the source lock')
        for notice in pinned.get('notices', []):
            expected = {'bytes': notice['bytes'], 'sha256': notice['sha256']}
            if files.get(notice['path']) != expected or files.get('source/' + notice['path']) != expected:
                raise ValueError('portable bridge notice differs from its source lock: ' + notice['path'])
        wheel_paths = []
        for row in pinned['packages'].values():
            name = 'runtime/wheels/' + row['filename']
            if files.get(name) != {'bytes': row['bytes'], 'sha256': row['sha256']}:
                raise ValueError('portable bridge wheel differs from its source lock: ' + name)
            wheel_paths.append('wheels/' + row['filename'])
        paths = [line.strip() for line in read('runtime/python313._pth').decode('utf-8').splitlines()
                 if line.strip() and not line.lstrip().startswith('#')]
        if paths != ['python313.zip', '.', *wheel_paths] or 'Bridge.cmd' not in files:
            raise ValueError('portable bridge runtime search path or launcher is incomplete')
    return {'source': source, 'files': len(files), 'local_assets': build.get('local_assets') is True,
            'asciiomium_source': donor['source_revision'] if donor else None,
            'portable_bridge': bridge is not None}


def verify(path, expected_source=None):
    path = Path(path)
    if path.is_dir():
        files = {}
        total = 0
        for item in path.rglob('*'):
            info = item.lstat()
            if item.is_symlink() or getattr(info, 'st_file_attributes', 0) & 0x400:
                raise ValueError('package contains a symlink or reparse point')
            if item.is_file():
                name = item.relative_to(path).as_posix()
                if not valid_name(name):
                    raise ValueError('unsafe package filename')
                files[name] = item
                total += info.st_size
                if info.st_size > MAX_FILE_BYTES or total > MAX_TOTAL_BYTES:
                    raise ValueError('unexpected package size')
            elif not item.is_dir():
                raise ValueError('package contains a non-regular file')
        if len({name.casefold() for name in files}) != len(files):
            raise ValueError('package contains Windows filename collisions')
        def read(name):
            if files[name].stat().st_size > 4 * 1024 * 1024:
                raise ValueError('unexpected package metadata size')
            return files[name].read_bytes()
        def measure(name):
            with files[name].open('rb') as stream:
                checksum = hashlib.file_digest(stream, 'sha256').hexdigest()
            return {'bytes': files[name].stat().st_size, 'sha256': checksum}
        return _validate(read, measure, files, expected_source)
    with zipfile.ZipFile(path) as archive:
        files = {}
        total = 0
        for item in archive.infolist():
            if item.is_dir():
                continue
            name = item.filename.removeprefix('PocketPlasma/')
            mode = item.external_attr >> 16
            if (not item.filename.startswith('PocketPlasma/') or not valid_name(name)
                    or stat.S_ISLNK(mode) or name in files):
                raise ValueError('unsafe or duplicate package ZIP entry')
            total += item.file_size
            if item.file_size > MAX_FILE_BYTES or total > MAX_TOTAL_BYTES:
                raise ValueError('unexpected package size')
            files[name] = item
        if len({name.casefold() for name in files}) != len(files):
            raise ValueError('package contains Windows filename collisions')
        def read(name):
            if files[name].file_size > 4 * 1024 * 1024:
                raise ValueError('unexpected package metadata size')
            return archive.read(files[name])
        def measure(name):
            with archive.open(files[name]) as stream:
                checksum = hashlib.file_digest(stream, 'sha256').hexdigest()
            return {'bytes': files[name].file_size, 'sha256': checksum}
        return _validate(read, measure, files, expected_source)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('package', nargs='?', type=Path, default=Path(__file__).resolve().parent)
    cli.add_argument('--expected-source')
    args = cli.parse_args()
    try:
        result = verify(args.package, args.expected_source)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        cli.exit(1, f'Package verification FAILED: {exc}\n')
    print(json.dumps({'verified': True, **result}, sort_keys=True))


if __name__ == '__main__':
    main()
