"""Failure-path regressions for staging, offline assets and the loopback launcher."""
import hashlib
import http.client
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import local_assets
from tools.launch import SiteHandler, create_server
from tools.prepare import ROOT, stage


class StagingFailureTests(unittest.TestCase):
    def test_bad_assets_preserve_working_site_and_allow_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = Path(tmp) / 'site'
            stage(site)
            before = {str(p.relative_to(site)): p.read_bytes() for p in site.rglob('*') if p.is_file()}
            missing_assets = Path(tmp) / 'assets'
            missing_assets.mkdir()
            (missing_assets / 'MANIFEST.json').write_text('{}')
            with self.assertRaises(ValueError):
                stage(site, missing_assets)
            self.assertEqual(before, {str(p.relative_to(site)): p.read_bytes() for p in site.rglob('*') if p.is_file()})
            stage(site)
            self.assertTrue((site / 'web' / 'index.html').is_file())
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ['assets', 'site'])

    def test_failed_first_stage_leaves_no_unmarked_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = Path(tmp) / 'site'
            with self.assertRaises(FileNotFoundError):
                stage(site, Path(tmp) / 'missing')
            self.assertFalse(site.exists())
            stage(site)
            self.assertTrue((site / 'POCKETPLASMA_PROVENANCE.json').is_file())

    def test_symlink_and_malformed_markers_do_not_delete_user_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = Path(tmp) / 'site'
            site.mkdir()
            (site / 'sentinel').write_text('retain')
            (site / 'POCKETPLASMA_PROVENANCE.json').write_text('[]')
            with self.assertRaises(ValueError):
                stage(site)
            self.assertEqual((site / 'sentinel').read_text(), 'retain')


class AssetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.content = b'locked renderer fixture'
        self.rows = {'fixture/runtime.js': {
            'url': 'https://example.invalid/runtime.js',
            'sha256': hashlib.sha256(self.content).hexdigest(),
            'bytes': len(self.content),
        }}
        self.lock = patch.object(local_assets, 'locked_assets', return_value=self.rows)
        self.lock.start()
        self.addCleanup(self.lock.stop)
        self.file = self.root / 'fixture' / 'runtime.js'
        self.file.parent.mkdir()
        self.file.write_bytes(self.content)
        (self.root / 'MANIFEST.json').write_text(json.dumps(self.rows))

    def test_valid_cached_assets_need_no_network(self):
        with patch.object(local_assets.urllib.request, 'urlopen', side_effect=AssertionError('network should not be used')):
            local_assets.acquire(self.root)
            self.assertEqual(local_assets.verify(self.root), self.rows)

    def test_changing_manifest_cannot_authorize_changed_bytes(self):
        changed = b'changed renderer fixture'
        self.file.write_bytes(changed)
        forged = json.loads(json.dumps(self.rows))
        forged['fixture/runtime.js'].update(bytes=len(changed), sha256=hashlib.sha256(changed).hexdigest())
        (self.root / 'MANIFEST.json').write_text(json.dumps(forged))
        with self.assertRaisesRegex(ValueError, 'committed lock'):
            local_assets.verify(self.root)

    def test_unchanged_manifest_rejects_corrupt_content(self):
        self.file.write_bytes(b'X' * len(self.content))
        with self.assertRaisesRegex(ValueError, 'content mismatch'):
            local_assets.verify(self.root)


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.site = Path(self.temp.name) / 'site'
        (self.site / 'web').mkdir(parents=True)
        (self.site / 'web' / 'index.html').write_text('<h1>PocketPlasma fixture</h1>')
        (self.site / 'web' / 'test.mjs').write_text('export const value=1;')
        (self.site / 'web' / 'test.wasm').write_bytes(b'\0asm')
        (self.site / 'POCKETPLASMA_PROVENANCE.json').write_text(json.dumps({'integration_sha': 'a' * 40, 'local_assets': True}))
        self.logs = patch.object(SiteHandler, 'log_message')
        self.logs.start()
        self.addCleanup(self.logs.stop)
        self.server = create_server(self.site, 0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def request(self, path, host=None, method='GET'):
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=2)
        try:
            connection.request(method, path, headers={'Host': host} if host else {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def test_serves_modules_wasm_and_source_health_on_requested_port(self):
        self.assertEqual(self.request('/web/')[0], 200)
        for name, mime in [('test.mjs', 'text/javascript'), ('test.wasm', 'application/wasm')]:
            status, headers, _ = self.request('/web/' + name)
            self.assertEqual(status, 200)
            self.assertEqual(headers['Content-type'], mime)
            self.assertEqual(headers['X-Content-Type-Options'], 'nosniff')
        health = json.loads(self.request('/__pocketplasma__/health')[2])
        self.assertEqual(health, {'application': 'PocketPlasma', 'source': 'a' * 40, 'local_assets': True})
        self.assertEqual(self.request('/__pocketplasma__/health', method='HEAD')[2], b'')

    def test_rejects_foreign_hosts_directory_listing_and_symlink_escape(self):
        self.assertEqual(self.request('/web/', 'example.invalid')[0], 403)
        self.assertEqual(self.request('/')[0], 403)
        self.assertEqual(self.request('/.git/config')[0], 403)
        outside = Path(self.temp.name) / 'private.txt'
        outside.write_text('not served')
        try:
            (self.site / 'web' / 'outside.txt').symlink_to(outside)
        except OSError:
            return  # Windows runners may not grant symlink creation to the test account.
        self.assertEqual(self.request('/web/outside.txt')[0], 403)

    def test_busy_port_reports_a_recoverable_error(self):
        process = subprocess.run([
            sys.executable, str(ROOT / 'tools' / 'launch.py'), '--site', str(self.site),
            '--port', str(self.server.server_port), '--no-open',
        ], capture_output=True, text=True, timeout=5)
        self.assertNotEqual(process.returncode, 0)
        self.assertIn('select --port', process.stderr)
        self.assertNotIn('Traceback', process.stderr)


if __name__ == '__main__':
    unittest.main()
