"""Exercise the generated Windows batch entry point and its real loopback server.

This uses the extracted evaluator's embedded Python without opening a browser,
CEF or any device. The separate native campaign qualifies the actual CEF host.
"""
import argparse
import hashlib
import http.client
import json
import os
import socket
import subprocess
import tempfile
import time
from pathlib import Path


def request(port, path):
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=1)
    try:
        connection.request('GET', path)
        response = connection.getresponse()
        body = response.read(1024 * 1024)
        if response.status != 200:
            raise ValueError(f'{path}: HTTP {response.status}')
        return body
    finally:
        connection.close()


def listening(port):
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=.2):
            return True
    except OSError:
        return False


def run(package, source, result):
    if os.name != 'nt':
        raise ValueError('this qualification requires actual Windows cmd.exe')
    package = Path(package).resolve()
    if ' ' not in str(package):
        raise ValueError('qualification requires an extracted path containing spaces')
    # /s /c removes only the enclosing quote pair, retaining the quoted batch
    # filename. Pass one explicit Windows command line instead of CRT-escaping
    # a nested cmd.exe argument. All flags/ports below are generated here.
    if any(character in str(package) for character in ('"', '%', '!', '\r', '\n')):
        raise ValueError('qualification path has unsupported cmd.exe expansion characters')
    entry = package / '000PLAY.bat'
    if entry.read_bytes() != (package / 'Launch.cmd').read_bytes():
        raise ValueError('the two ordinary-browser batch aliases differ')
    if json.loads((package / 'BUILD.json').read_bytes())['source'] != source:
        raise ValueError('package identity differs from the requested source')
    cmd = Path(os.environ['SystemRoot']) / 'System32' / 'cmd.exe'
    taskkill = cmd.with_name('taskkill.exe')
    with socket.socket() as reservation:
        reservation.bind(('127.0.0.1', 0))
        port = reservation.getsockname()[1]
    command = f'"{cmd}" /d /s /c ""{entry}" --no-open --port {port}"'
    result.update(source=source, entrypoint='000PLAY.bat', launch_cmd_identical=True,
                  entrypoint_sha256=hashlib.sha256(entry.read_bytes()).hexdigest(),
                  package_path_contains_spaces=True, port=port,
                  working_directory_outside_package=True)
    with tempfile.TemporaryDirectory(prefix='pocket batch caller ') as caller, tempfile.TemporaryFile() as log:
        started = time.monotonic()
        process = subprocess.Popen(command, executable=str(cmd), cwd=caller,
                                   stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                   creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW)
        try:
            deadline = time.monotonic() + 15
            last_failure = 'server has not answered'
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise ValueError(f'batch entry exited before serving: {process.returncode}')
                try:
                    health = json.loads(request(port, '/__pocketplasma__/health'))
                    if health != {'application': 'PocketPlasma', 'source': source, 'local_assets': True}:
                        raise ValueError('unexpected source identity from the loopback server')
                    if b'pocket/controller.mjs' not in request(port, '/web/'):
                        raise ValueError('the real Studio HTML was not served')
                    result['health'] = health
                    result['studio_html_served'] = True
                    result['startup_seconds'] = time.monotonic() - started
                    break
                except (OSError, ValueError, http.client.HTTPException) as error:
                    last_failure = str(error)
                    time.sleep(.05)
            else:
                raise ValueError('batch startup timed out: ' + last_failure)
        finally:
            # Keep the original Popen process handle until cleanup completes.
            # Never terminate by executable name or inspect unrelated processes.
            result['cleanup'] = {'taskkill_scoped_to_launched_pid': True,
                                 'taskkill_returncode': None,
                                 'early_exit_code': process.poll()}
            try:
                if process.poll() is None:
                    cleanup = subprocess.run([str(taskkill), '/PID', str(process.pid), '/T', '/F'],
                                             stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
                    result['cleanup']['taskkill_returncode'] = cleanup.returncode
                process.wait(timeout=5)
                deadline = time.monotonic() + 3
                while listening(port) and time.monotonic() < deadline:
                    time.sleep(.05)
            except (OSError, subprocess.SubprocessError) as error:
                result['cleanup']['failure'] = str(error)
            finally:
                result['cleanup']['loopback_server_stopped'] = not listening(port)
                log.seek(0, os.SEEK_END)
                log.seek(max(0, log.tell() - 8192))
                result['output_tail'] = log.read().decode('utf-8', errors='replace')
            # Preserve the original startup exception and its captured output
            # when startup failed; a successful start also requires cleanup.
            if result.get('studio_html_served') and (
                    result['cleanup']['taskkill_returncode'] != 0
                    or result['cleanup'].get('failure')
                    or not result['cleanup']['loopback_server_stopped']):
                raise ValueError('owned batch process tree did not stop cleanly')


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--package', type=Path, required=True)
    cli.add_argument('--expected-source', required=True)
    cli.add_argument('--output', type=Path, required=True)
    args = cli.parse_args()
    result = {'schema': 'pocketplasma-windows-entry-v1', 'passed': False,
              'browser_launched': False, 'cef_launched': False, 'physical_device_tested': False,
              'scope': 'Actual Windows batch entry, bundled Python and loopback HTTP only'}
    try:
        run(args.package, args.expected_source, result)
        result['passed'] = True
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        result['failure'] = f'{type(error).__name__}: {error}'
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result, sort_keys=True))
    if not result['passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
