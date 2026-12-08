"""Build an auditable Windows evaluator from a full Git commit and pinned Python.

The bundle includes the complete corresponding source, renderer licences, an
integrity manifest and a standalone verifier. No working-tree edits are staged
under an unrelated source identity.
"""
import argparse
import datetime
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

try:
    from tools.prepare import ROOT
    from tools.local_assets import verify as verify_assets
    from tools.verify_package import SCHEMA, valid_name, verify
    from tools.asciiomium import install as install_asciiomium
    from tools.bridge_deps import install as install_bridge_wheels
except ModuleNotFoundError:
    from prepare import ROOT
    from local_assets import verify as verify_assets
    from verify_package import SCHEMA, valid_name, verify
    from asciiomium import install as install_asciiomium
    from bridge_deps import install as install_bridge_wheels

PYTHON_VERSION = '3.14.10'
PYTHON_ABI = ''.join(PYTHON_VERSION.split('.')[:2])
PYTHON_URL = f'https://www.python.org/ftp/python/{PYTHON_VERSION}/python-{PYTHON_VERSION}-embed-amd64.zip'
PYTHON_SHA256 = '90905e64a840557d8c1bc4f5b74db3d7ee85e3ffb217611cac1c7813acea4159'
PYTHON_BYTES = 12619664


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def git(*args):
    return subprocess.check_output(['git', '-C', str(ROOT), *args])


def export_source(destination, source):
    if not re.fullmatch(r'[0-9a-f]{40}', source):
        raise ValueError('--source must be the full 40-character Git commit SHA')
    actual = git('rev-parse', '--verify', source + '^{commit}').decode().strip()
    if actual != source:
        raise ValueError('source is not the requested commit')
    # `git archive` applies working-tree conversions, including core.autocrlf
    # on Windows. Read literal Git blobs so source custody never depends on
    # checkout settings, export-subst/export-ignore attributes, or filters.
    entries = []
    seen = set()
    for record in git('ls-tree', '-rz', source).split(b'\0'):
        if not record:
            continue
        description, raw_name = record.split(b'\t', 1)
        mode, kind, object_id = description.split(b' ')
        name = raw_name.decode('utf-8')
        if (kind != b'blob' or mode not in (b'100644', b'100755')
                or not valid_name(name) or name.casefold() in seen):
            raise ValueError('unexpected or colliding source entry: ' + name)
        seen.add(name.casefold())
        entries.append((name, object_id))
    contents = subprocess.check_output(
        ['git', '-C', str(ROOT), 'cat-file', '--batch'],
        input=b''.join(object_id + b'\n' for _, object_id in entries),
    )
    stream = io.BytesIO(contents)
    for name, object_id in entries:
        actual, kind, raw_size = stream.readline().rstrip(b'\n').split(b' ')
        size = int(raw_size)
        if actual != object_id or kind != b'blob' or size < 0:
            raise ValueError('unexpected Git source blob: ' + name)
        content = stream.read(size)
        checksum = hashlib.sha1(b'blob ' + str(size).encode('ascii') + b'\0' + content).hexdigest()
        if len(content) != size or stream.read(1) != b'\n' or checksum != object_id.decode('ascii'):
            raise ValueError('source blob identity mismatch: ' + name)
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    if stream.read(1):
        raise ValueError('unexpected trailing Git source data')
    # These are the build-time helpers imported by this process. The renderer,
    # launcher and all other sources below come only from the exported commit.
    for name in ('package_windows.py', 'verify_package.py', 'prepare.py', 'local_assets.py', 'assets.lock.json', 'asciiomium.py',
                 'asciiomium.lock.json', 'bridge_deps.py', 'bridge.lock.json'):
        if (destination / 'tools' / name).read_bytes() != (ROOT / 'tools' / name).read_bytes():
            raise ValueError('packaging tools differ from --source; commit changes or use the matching checkout')
    return git('rev-parse', source + '^{tree}').decode().strip()


def extract_python(embedded, destination):
    if embedded.stat().st_size != PYTHON_BYTES or digest(embedded) != PYTHON_SHA256:
        raise ValueError('Python ZIP does not match the pinned official Windows x64 runtime: ' + PYTHON_URL)
    destination.mkdir()
    with zipfile.ZipFile(embedded) as archive:
        names = set()
        for member in archive.infolist():
            name = member.filename
            if (member.is_dir() or not valid_name(name) or '/' in name
                    or name.casefold() in names):
                raise ValueError('unexpected embedded Python member')
            names.add(name.casefold())
            with archive.open(member) as src, (destination / name).open('wb') as dst:
                shutil.copyfileobj(src, dst)
    for name in ('python.exe', f'python{PYTHON_ABI}.dll', f'python{PYTHON_ABI}.zip', f'python{PYTHON_ABI}._pth', 'LICENSE.txt'):
        if not (destination / name).is_file():
            raise ValueError('incomplete Windows embeddable Python distribution')


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def package(embedded, output, source, assets=None, asciiomium=None, bridge_wheels=None):
    embedded = Path(embedded).resolve()
    output = Path(output).resolve()
    assets = Path(assets).resolve() if assets is not None else None
    if assets is not None:
        verify_assets(assets)
    with tempfile.TemporaryDirectory(prefix='pocket-package-') as tmp:
        root = Path(tmp) / 'PocketPlasma'
        root.mkdir()
        source_root = root / 'source'
        source_tree = export_source(source_root, source)
        extract_python(embedded, root / 'runtime')
        bridge = install_bridge_wheels(bridge_wheels, root / 'runtime') if bridge_wheels is not None else None
        # A developer's PYTHONPATH or sitecustomize must not inject uncommitted
        # code into the exported stager. It needs only stdlib and this export.
        bootstrap = (
            'import runpy,sys; from pathlib import Path; '
            'script=Path(sys.argv.pop(1)).resolve(); '
            'sys.path[:0]=[str(script.parent),str(script.parent.parent)]; '
            'sys.argv[0]=str(script); runpy.run_path(str(script),run_name="__main__")'
        )
        command = [sys.executable, '-I', '-S', '-B', '-c', bootstrap,
                   str(source_root / 'tools' / 'prepare.py'), '--output', str(root / 'site')]
        if assets is not None:
            command += ['--assets', str(assets)]
        subprocess.run(command, cwd=source_root, check=True)
        provenance = root / 'site' / 'POCKETPLASMA_PROVENANCE.json'
        metadata = json.loads(provenance.read_text(encoding='utf-8'))
        metadata['integration_sha'] = source
        metadata['integration_tree'] = source_tree
        metadata['integration_dirty'] = False
        write_json(provenance, metadata)
        shutil.copyfile(source_root / 'tools' / 'launch.py', root / 'launch.py')
        shutil.copyfile(source_root / 'tools' / 'verify_package.py', root / 'verify_package.py')
        shutil.copytree(source_root / 'docs', root / 'docs')
        donor = install_asciiomium(asciiomium, root / 'asciiomium') if asciiomium is not None else None
        if donor:
            write_json(root / 'ASCIIOMIUM.json', donor)
        launch = (
            '@echo off\r\ncd /d "%~dp0"\r\n'
            '"%~dp0runtime\\python.exe" "%~dp0launch.py" --site "%~dp0site" %*\r\n'
            'if errorlevel 1 (\r\n  echo.\r\n  echo PocketPlasma could not start. See the message above.\r\n  pause\r\n)\r\n'
        )
        for name in ('Launch.cmd', '000PLAY.bat'):
            (root / name).write_bytes(launch.encode('ascii'))
        if donor:
            native = launch.replace('--site "%~dp0site"', '--site "%~dp0site" --asciiomium "%~dp0asciiomium\\asciiomium_live.exe"')
            (root / 'Launch-ASCIIomium.cmd').write_bytes(native.encode('ascii'))
        if bridge:
            (root / 'Bridge.cmd').write_bytes((
                '@echo off\r\ncd /d "%~dp0"\r\n'
                '"%~dp0runtime\\python.exe" -B "%~dp0source\\tools\\serial_bridge.py" %*\r\n'
                'if errorlevel 1 (\r\n  echo.\r\n'
                '  echo Specify the actual CDC port: Bridge.cmd --port COM5\r\n'
                '  echo For an alternate web port: Bridge.cmd --port COM5 --web-port 8001\r\n'
                '  pause\r\n)\r\n'
            ).encode('ascii'))
        (root / 'Verify.cmd').write_bytes((
            '@echo off\r\ncd /d "%~dp0"\r\n'
            '"%~dp0runtime\\python.exe" "%~dp0verify_package.py" "%~dp0." %*\r\n'
            'pause\r\n'
        ).encode('ascii'))
        dependencies = 'Renderer assets are bundled locally.' if assets is not None else 'Internet is required for pinned Pyodide and xterm assets.'
        (root / 'START-HERE.txt').write_text(
            'PocketPlasma - Windows x64 evaluator\n\n'
            'Extract the complete ZIP, then double-click 000PLAY.bat or Launch.cmd.\n'
            'Keep the ordinary-browser server window open. Ctrl+C in that window stops it.\n'
            + dependencies + '\nThe browser simulator needs no board.\n\n'
            'If port 8000 is in use: Launch.cmd --port 8001\n'
            'For a matching serial bridge, start it separately with --web-port 8001.\n' +
            ('Offline serial fallback is included: Bridge.cmd --port COM5\n'
             'Choose the actual CDC port, then select Local bridge in the application.\n' if bridge else '') +
            ('Optional included terminal host: Launch-ASCIIomium.cmd\n'
             'For a plasma presentation: Launch-ASCIIomium.cmd --stage\n' if donor else
             'Optional external ASCIIomium: Launch.cmd --asciiomium "C:\\path\\asciiomium_live.exe"\n') +
            'In ASCIIomium, Ctrl+Alt+Q closes the host and its server; Ctrl+C goes to the page.\n'
            'For native exports, add --downloads "C:\\path\\PocketPlasma-exports" when launching.\n'
            'Without that option the host denies downloads. Each export uses a new download-* folder/download.bin.\n'
            'Wait for the host completion notice; rename completed JSON exports to .json and PNG captures to .png.\n'
            'The pinned native host cancels file pickers. Use the ordinary browser for Import preset and Replay file.\n' +
            'Presentation view also works with Launch.cmd --stage. Use Exit stage or Escape to return.\n' +
            'See docs/QUICKSTART.md for launch, export and recovery guidance.\n'
            'Verify.cmd checks every file. BUILD.json identifies the exact source commit.\n'
            'Complete corresponding source and licences are in source/.\n\n'
            'Draft/HOLD: this package is not proof of physical hardware, CEF permissions,\n'
            'sensor orientation, LED wiring or thermal acceptance. See docs/.\n', encoding='utf-8')
        write_json(root / 'BUILD.json', {
            'schema': SCHEMA, 'source': source, 'source_tree': source_tree,
            'python_url': PYTHON_URL, 'python_zip_sha256': PYTHON_SHA256,
            'python_version': PYTHON_VERSION,
            'staging_python': {'version': sys.version.split()[0], 'flags': ['-I', '-S', '-B'],
                               'source_imports': 'exported Git snapshot'},
            'build_git_resolution': 'inherited build-host PATH',
            'local_assets': assets is not None, 'physical_tested': False,
            'asciiomium': donor,
            'bridge': bridge,
        })
        manifest = {'schema': SCHEMA, 'files': {}}
        for path in sorted(root.rglob('*')):
            if path.is_file():
                manifest['files'][path.relative_to(root).as_posix()] = {
                    'sha256': digest(path), 'bytes': path.stat().st_size,
                }
        write_json(root / 'MANIFEST.json', manifest)
        # Use a fixed timestamp and permissions so equivalent inputs yield the
        # same archive; host filesystem metadata must not change its identity.
        timestamp = int(git('show', '-s', '--format=%ct', source).decode().strip())
        epoch = max(315532800, min(timestamp, 4354819198))
        date = datetime.datetime.fromtimestamp(epoch, datetime.timezone.utc).timetuple()[:6]
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(prefix='.' + output.name, suffix='.tmp', dir=output.parent, delete=False) as handle:
            temporary = Path(handle.name)
        try:
            with zipfile.ZipFile(temporary, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
                for path in sorted(root.rglob('*')):
                    if not path.is_file():
                        continue
                    info = zipfile.ZipInfo(path.relative_to(root.parent).as_posix(), date_time=date)
                    info.compress_type = zipfile.ZIP_DEFLATED
                    info.create_system = 3
                    info.external_attr = 0o100644 << 16
                    info.file_size = path.stat().st_size
                    with path.open('rb') as src, archive.open(info, 'w') as dst:
                        shutil.copyfileobj(src, dst, 1024 * 1024)
            result = verify(temporary, source)
            archive_sha = digest(temporary)
            os.replace(temporary, output)
            output.with_suffix(output.suffix + '.sha256').write_text(archive_sha + '  ' + output.name + '\n', encoding='utf-8')
        finally:
            temporary.unlink(missing_ok=True)
        return {'output': str(output), 'sha256': archive_sha, **result}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--python-zip', required=True, type=Path)
    cli.add_argument('--output', required=True, type=Path)
    cli.add_argument('--source', required=True)
    cli.add_argument('--assets', type=Path)
    cli.add_argument('--asciiomium', type=Path, help='Optional verified donor directory, package ZIP or Actions artifact')
    cli.add_argument('--bridge-wheels', type=Path, help='Include the locked offline serial bridge dependencies')
    args = cli.parse_args()
    try:
        result = package(args.python_zip, args.output, args.source, args.assets, args.asciiomium, args.bridge_wheels)
    except (OSError, ValueError, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
        cli.exit(1, f'Packaging failed: {exc}\n')
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
