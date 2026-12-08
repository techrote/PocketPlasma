"""Real process/HTTP launcher integration with an explicitly fake native host.

The separate Windows CEF campaign executes the actual pinned donor. This fixture
checks launcher orchestration, quoting, origin selection and exit propagation.
"""
import contextlib
import io
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from tools import launch
from tools.prepare import ROOT


HOST_FIXTURE = r'''
import argparse, http.client, json, os, sys, time
from pathlib import Path
from urllib.parse import urlsplit
cli = argparse.ArgumentParser(description='Fake native host for launcher qualification only')
for name in ('url', 'width', 'height', 'fps', 'cef-fps', 'colors', 'profile', 'downloads'):
    cli.add_argument('--' + name, required=True)
args = cli.parse_args()
url = urlsplit(args.url)
deadline = time.monotonic() + 4
while True:
    connection = http.client.HTTPConnection(url.hostname, url.port, timeout=1)
    try:
        connection.request('GET', '/__pocketplasma__/health')
        response = connection.getresponse()
        assert response.status == 200
        health = json.loads(response.read())
        connection.close()
        connection = http.client.HTTPConnection(url.hostname, url.port, timeout=1)
        connection.request('GET', url.path + '?' + url.query)
        response = connection.getresponse()
        assert response.status == 200 and b'launcher qualification fixture' in response.read()
        break
    except OSError:
        if time.monotonic() >= deadline: raise
        time.sleep(.02)
    finally:
        connection.close()
Path(os.environ['POCKET_LAUNCH_REPORT']).write_text(json.dumps({'args': vars(args), 'health': health}))
sys.exit(int(os.environ['POCKET_LAUNCH_EXIT']))
'''


class LauncherStartupFailureTests(unittest.TestCase):
    def exercise_watcher_failure(self, failure):
        """Inject failure after child creation without starting a process/socket."""
        events = []
        server = MagicMock()
        server.server_port = 8123
        server.__enter__.return_value = server
        server.__exit__.side_effect = lambda *args: events.append('server closed')
        child = MagicMock()
        child.returncode = None
        child.poll.side_effect = lambda: child.returncode

        def terminate():
            events.append('owned child terminated')
            child.returncode = -15

        def wait(timeout=None):
            if child.returncode is None:
                raise subprocess.TimeoutExpired('owned child fixture', timeout)
            events.append('owned child reaped')
            return child.returncode

        child.terminate.side_effect = terminate
        child.wait.side_effect = wait
        watcher = MagicMock()
        watcher.start.side_effect = failure
        argv = ['launch.py', '--port', '8123', '--asciiomium', sys.executable]
        observed = None
        with patch.object(sys, 'argv', argv), \
                patch.object(launch, 'create_server', return_value=server), \
                patch.object(launch.subprocess, 'Popen', return_value=child) as start, \
                patch.object(launch.threading, 'Thread', return_value=watcher), \
                contextlib.redirect_stdout(io.StringIO()):
            try:
                launch.main()
            except BaseException as exc:
                observed = exc

        start.assert_called_once()
        watcher.start.assert_called_once()
        server.serve_forever.assert_not_called()
        child.terminate.assert_called_once()
        child.kill.assert_not_called()
        self.assertEqual(events, ['owned child terminated', 'owned child reaped', 'server closed'])
        return child, observed

    def test_watcher_start_error_reaps_owned_child_and_preserves_error(self):
        failure = RuntimeError("can't start new thread")
        child, observed = self.exercise_watcher_failure(failure)
        self.assertIs(observed, failure)
        child.wait.assert_called_once_with(timeout=3)

    def test_watcher_start_interrupt_reaps_owned_child_after_grace_period(self):
        child, observed = self.exercise_watcher_failure(KeyboardInterrupt())
        self.assertIsNone(observed)
        self.assertEqual(child.wait.call_count, 2)
        self.assertTrue(all(call.kwargs == {'timeout': 3} for call in child.wait.call_args_list))


@unittest.skipUnless(os.name == 'posix', 'This subprocess fixture uses a POSIX shebang; actual CEF runs on Windows separately')
class NativeLauncherTests(unittest.TestCase):
    def test_shared_interrupt_allows_native_cleanup_before_forced_termination(self):
        with tempfile.TemporaryDirectory(prefix='native interrupt fixture ') as tmp:
            root = Path(tmp)
            site = root / 'site'
            (site / 'web').mkdir(parents=True)
            (site / 'web' / 'index.html').write_text('interrupt fixture')
            ready, cleaned = root / 'ready', root / 'cleaned'
            host = root / 'fake native host'
            host.write_text('#!' + sys.executable + '\n' + r'''
import os, signal, sys, time
from pathlib import Path
def stop(*args):
    time.sleep(.2)  # Model a native host that needs time to release resources.
    Path(os.environ['POCKET_CLEANED']).write_text('graceful')
    sys.exit(0)
signal.signal(signal.SIGINT, stop)
Path(os.environ['POCKET_READY']).write_text('ready')
time.sleep(8)
sys.exit(8)
''')
            host.chmod(0o755)
            with socket.socket() as reservation:
                reservation.bind(('127.0.0.1', 0))
                port = reservation.getsockname()[1]
            process = subprocess.Popen([
                sys.executable, str(ROOT / 'tools' / 'launch.py'), '--site', str(site),
                '--port', str(port), '--asciiomium', str(host),
            ], start_new_session=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, env={**os.environ, 'POCKET_READY': str(ready), 'POCKET_CLEANED': str(cleaned)})
            try:
                deadline = time.monotonic() + 4
                while not ready.exists() and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertTrue(ready.exists(), 'the fake native host did not start')
                # Only the process group created above receives this signal.
                os.killpg(process.pid, signal.SIGINT)
                stdout, stderr = process.communicate(timeout=7)
                self.assertEqual(process.returncode, 0, stdout + stderr)
                self.assertEqual(cleaned.read_text(), 'graceful')
                with self.assertRaises(OSError):
                    socket.create_connection(('127.0.0.1', port), timeout=.5)
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.communicate(timeout=2)

    def test_child_fetches_the_actual_site_then_stops_its_server_and_propagates_status(self):
        with tempfile.TemporaryDirectory(prefix='native launcher fixture ') as tmp:
            root = Path(tmp)
            site = root / 'site with spaces'
            (site / 'web').mkdir(parents=True)
            (site / 'web' / 'index.html').write_text('<h1>launcher qualification fixture</h1>')
            (site / 'POCKETPLASMA_PROVENANCE.json').write_text(json.dumps({'integration_sha': 'a' * 40, 'local_assets': True}))
            host = root / 'fake native host'
            host.write_text('#!' + sys.executable + '\n' + HOST_FIXTURE)
            host.chmod(0o755)
            profile_root = root / 'application data with spaces'
            downloads = root / 'explicit exports with spaces'
            report = root / 'host-observation.json'
            for status in (0, 7):
                with self.subTest(child_status=status):
                    with socket.socket() as reservation:
                        reservation.bind(('127.0.0.1', 0))
                        port = reservation.getsockname()[1]
                    environment = {**os.environ, 'LOCALAPPDATA': str(profile_root),
                                   'POCKET_LAUNCH_REPORT': str(report), 'POCKET_LAUNCH_EXIT': str(status)}
                    process = subprocess.run([
                        sys.executable, str(ROOT / 'tools' / 'launch.py'), '--site', str(site), '--port', str(port),
                        '--asciiomium', str(host), '--stage', '--downloads', str(downloads),
                        '--fps', '10', '--cef-fps', '20', '--colors', '256',
                    ], env=environment, capture_output=True, text=True, timeout=10)
                    self.assertEqual(process.returncode, 0 if status == 0 else 1, process.stderr)
                    observation = json.loads(report.read_text())
                    self.assertEqual(observation['health'], {'application': 'PocketPlasma', 'source': 'a' * 40, 'local_assets': True})
                    self.assertEqual(observation['args']['url'], f'http://127.0.0.1:{port}/web/?stage=1')
                    self.assertEqual(observation['args']['profile'], str(profile_root / 'PocketPlasma' / 'ASCIIomiumProfile'))
                    self.assertEqual(observation['args']['downloads'], str(downloads))
                    if status:
                        self.assertIn('ASCIIomium exited with status 7', process.stderr)
                    with self.assertRaises(OSError):
                        socket.create_connection(('127.0.0.1', port), timeout=.5)


if __name__ == '__main__':
    unittest.main()
