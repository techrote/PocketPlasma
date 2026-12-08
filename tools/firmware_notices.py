"""Preserve original notice files from the SDK inputs used by an IDF build.

The index describes file custody and collection scope. It does not assign a
license to PocketPlasma or determine the licensing of every linked object.
"""
import hashlib
import json
import os
import re
from pathlib import Path

MAX_FILES = 512
MAX_FILE_BYTES = 1024 * 1024
MAX_TOTAL_BYTES = 8 * 1024 * 1024
MAX_SCANNED_ENTRIES = 100000
NOTICE_NAME = re.compile(r'^(?:LICEN[CS]E|COPYING|COPYRIGHT|NOTICE)(?:[._-].*)?$', re.IGNORECASE)
NOTICE_DIRECTORIES = {'LICENSES', 'LICENCES', 'NOTICES'}


def _is_notice(relative):
    return bool(NOTICE_NAME.fullmatch(relative.name)) or any(
        part.upper() in NOTICE_DIRECTORIES for part in relative.parts[:-1])


def collect_notices(idf, build, managed, destination):
    """Copy bounded original bytes and return hashes relative to destination."""
    idf, build, managed = (Path(path).resolve() for path in (idf, build, managed))
    destination = Path(destination)
    if destination.exists():
        raise ValueError('notice destination must not already exist')
    if not idf.is_dir() or not managed.is_dir():
        raise ValueError('the SDK and resolved managed-component directories are required')
    descriptions = [build / 'project_description.json']
    bootloader = build / 'bootloader' / 'project_description.json'
    if bootloader.is_file():
        descriptions.append(bootloader)
    components = set()
    empty_component_entries = {}
    for description in descriptions:
        metadata = json.loads(description.read_bytes())
        paths = metadata.get('build_component_paths') if isinstance(metadata, dict) else None
        if not isinstance(paths, list) or not paths or not all(isinstance(path, str) for path in paths):
            raise ValueError('IDF project description has no component paths')
        # IDF 6.1 joins the build and optional test-component lists with a
        # semicolon before make_json_list serializes them. With no test
        # components that produces a trailing empty string, not a directory.
        empty_component_entries[description.relative_to(build).as_posix()] = paths.count('')
        for raw_path in paths:
            if raw_path == '':
                continue
            path = Path(raw_path)
            if not path.is_absolute():
                raise ValueError('IDF component paths must be absolute build inputs: ' + repr(raw_path))
            path = path.resolve()
            if path.is_relative_to(idf):
                relative = path.relative_to(idf)
                if len(relative.parts) < 2 or relative.parts[0] != 'components':
                    raise ValueError('unexpected SDK component root: ' + str(relative))
                if not path.is_dir():
                    raise ValueError('SDK component directory is missing: ' + str(relative))
                components.add(path)
    if not components:
        raise ValueError('no SDK components were identified by the actual build')

    managed_components = []
    for path in sorted(managed.iterdir()):
        if path.is_dir():
            if path.is_symlink() or not path.resolve().is_relative_to(managed):
                raise ValueError('managed component directory escapes its input root')
            managed_components.append(path)
    root_notice_directories = [path for path in sorted(idf.iterdir())
                               if path.is_dir() and path.name.upper() in NOTICE_DIRECTORIES]
    roots = [(idf, idf, 'esp-idf', False)]
    roots += [(path, idf, 'esp-idf', True) for path in root_notice_directories]
    roots += [(path, idf, 'esp-idf', True) for path in sorted(components)]
    roots += [(path, managed, 'managed-components', True) for path in managed_components]
    entries, folded = {}, set()
    total_bytes = 0
    scanned = 0
    destination.mkdir(parents=True)

    def preserve(path, source_root, namespace):
        nonlocal total_bytes
        relative = path.relative_to(source_root)
        if not _is_notice(relative):
            return
        if not path.resolve().is_relative_to(source_root) or not path.is_file():
            raise ValueError('notice file escapes its source root or is not a regular file')
        name = namespace + '/' + relative.as_posix()
        if name in entries:
            return  # App and bootloader descriptions can name the same input.
        if name.casefold() in folded:
            raise ValueError('notice paths collide on case-insensitive filesystems')
        size = path.stat().st_size
        if (size > MAX_FILE_BYTES or len(entries) >= MAX_FILES
                or total_bytes + size > MAX_TOTAL_BYTES):
            raise ValueError('original notice inventory exceeds its bounded size')
        payload = path.read_bytes()
        if len(payload) != size:
            raise ValueError('original notice changed during collection')
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)
        entries[name] = {'bytes': size, 'sha256': hashlib.sha256(payload).hexdigest()}
        folded.add(name.casefold())
        total_bytes += size

    for selected, source_root, namespace, recursive in roots:
        if recursive:
            for parent, directories, names in os.walk(selected, followlinks=False):
                directories[:] = sorted(name for name in directories if name not in ('.git', '.svn', '__pycache__'))
                scanned += len(directories) + len(names)
                if scanned > MAX_SCANNED_ENTRIES:
                    raise ValueError('component notice discovery exceeds its bounded inventory')
                for name in sorted(names):
                    preserve(Path(parent) / name, source_root, namespace)
        else:
            for path in sorted(selected.iterdir()):
                if path.is_file():
                    preserve(path, source_root, namespace)
    if not entries:
        raise ValueError('no original notice files were available from the build inputs')
    index = {
        'schema': 'pocketplasma-firmware-notices-v1',
        'scope': 'Original SDK-root notices, notices in SDK app/bootloader build components, and resolved managed components',
        'selection': 'LICENSE/LICENCE, COPYING, COPYRIGHT, NOTICE names and LICENSES/LICENCES/NOTICES directories',
        'sdk_components': [path.relative_to(idf).as_posix() for path in sorted(components)],
        'sdk_root_notice_directories': [path.name for path in root_notice_directories],
        'managed_components': [path.name for path in managed_components],
        'project_descriptions': [path.relative_to(build).as_posix() for path in descriptions],
        'empty_component_entries_ignored': empty_component_entries,
        'files': dict(sorted(entries.items())),
        'bytes': total_bytes,
    }
    payload = (json.dumps(index, indent=2, sort_keys=True) + '\n').encode('utf-8')
    (destination / 'INDEX.json').write_bytes(payload)
    return {**{name: row['sha256'] for name, row in entries.items()},
            'INDEX.json': hashlib.sha256(payload).hexdigest()}
