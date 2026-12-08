"""Locked-donor validation using non-executable archive fixtures."""
import hashlib
import io
import json
import os
import tempfile
import unittest
import urllib.error
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

from tools import asciiomium


def checksum(content):
    return hashlib.sha256(content).hexdigest()


class DonorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        provenance = json.dumps({
            'schema': 'asciiomium-package-provenance-v1',
            'source': {'revision': 'a' * 40, 'tree': 'b' * 40, 'dirty': False},
        }).encode()
        self.files = {
            'PROVENANCE.json': provenance,
            'verify_package.py': b'# non-executable fixture verifier\n',
            'asciiomium_live.exe': b'NONEXECUTABLE HOST TEST FIXTURE',
            'libcef.dll': b'NONEXECUTABLE CEF TEST FIXTURE',
            'licenses/CEF-LICENSE.txt': b'fixture notice',
        }
        manifest = {'schema': 'asciiomium-package-manifest-v1', 'files': {
            name: {'bytes': len(content), 'sha256': checksum(content)} for name, content in self.files.items()
        }}
        self.files['SHA256SUMS.json'] = json.dumps(manifest).encode()
        self.inner = self.root / 'donor.zip'
        with zipfile.ZipFile(self.inner, 'w') as archive:
            for name, content in self.files.items():
                archive.writestr(name, content)
        self.outer = self.root / 'artifact.zip'
        with zipfile.ZipFile(self.outer, 'w') as archive:
            archive.writestr('donor.zip', self.inner.read_bytes())
        self.pinned = {
            'schema': 'pocketplasma-asciiomium-v1', 'repository': 'techrote/ASCIIomium',
            'source_revision': 'a' * 40, 'source_tree': 'b' * 40, 'artifact_id': 1,
            'manifest_sha256': checksum(self.files['SHA256SUMS.json']),
            'provenance_sha256': checksum(self.files['PROVENANCE.json']),
            'verifier_sha256': checksum(self.files['verify_package.py']),
            'package_name': 'donor.zip', 'package_sha256': checksum(self.inner.read_bytes()),
            'package_bytes': self.inner.stat().st_size,
            'artifact_sha256': checksum(self.outer.read_bytes()), 'artifact_bytes': self.outer.stat().st_size,
        }
        self.lock = patch.object(asciiomium, 'lock', return_value=self.pinned)
        self.lock.start()
        self.addCleanup(self.lock.stop)

    def test_saved_artifact_installs_exact_files_and_reuses_cache_offline(self):
        output = self.root / 'installed'
        asciiomium.acquire(output, self.outer)
        self.assertEqual(asciiomium.verify(output), self.pinned)
        with patch.object(asciiomium, 'download', side_effect=AssertionError('unexpected network')):
            asciiomium.acquire(output)
        self.assertEqual({str(path.relative_to(output)): path.read_bytes() for path in output.rglob('*') if path.is_file()}, self.files)

    def test_modified_removed_and_extra_files_are_rejected(self):
        output = self.root / 'installed'
        asciiomium.install(self.inner, output)
        library = output / 'libcef.dll'
        original = library.read_bytes()
        library.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'file mismatch'):
            asciiomium.verify(output)
        library.write_bytes(original)
        (output / 'extra').write_text('unexpected')
        with self.assertRaisesRegex(ValueError, 'file mismatch'):
            asciiomium.verify(output)
        (output / 'extra').unlink()
        library.unlink()
        with self.assertRaisesRegex(ValueError, 'missing or extra'):
            asciiomium.verify(output)

    def test_self_rewritten_manifest_cannot_authorize_other_payload(self):
        output = self.root / 'installed'
        asciiomium.install(self.inner, output)
        manifest = json.loads((output / 'SHA256SUMS.json').read_bytes())
        content = b'changed and rehashed'
        (output / 'libcef.dll').write_bytes(content)
        manifest['files']['libcef.dll'] = {'bytes': len(content), 'sha256': checksum(content)}
        (output / 'SHA256SUMS.json').write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, 'metadata differs'):
            asciiomium.verify(output)

    def test_different_source_and_changed_archive_are_rejected(self):
        self.pinned['source_revision'] = 'c' * 40
        with self.assertRaisesRegex(ValueError, 'source identity'):
            asciiomium.install(self.inner, self.root / 'wrong-source')
        self.pinned['source_revision'] = 'a' * 40
        changed = self.root / 'changed.zip'
        changed.write_bytes(self.inner.read_bytes() + b'changed')
        with self.assertRaisesRegex(ValueError, 'not the locked package'):
            asciiomium.install(changed, self.root / 'changed')

    def test_unsafe_zip_path_is_rejected_before_extraction(self):
        dangerous = self.root / 'danger.zip'
        with zipfile.ZipFile(dangerous, 'w') as archive:
            archive.writestr('../outside.txt', b'not written')
        self.pinned.update(package_sha256=checksum(dangerous.read_bytes()), package_bytes=dangerous.stat().st_size)
        with self.assertRaisesRegex(ValueError, 'unsafe'):
            asciiomium.install(dangerous, self.root / 'rejected')
        self.assertFalse((self.root / 'outside.txt').exists())

    def test_github_token_is_not_forwarded_to_artifact_storage(self):
        redirect = 'https://storage.example.invalid/signed-artifact'
        opener = Mock()
        opener.open.side_effect = urllib.error.HTTPError('https://api.github.com/', 302, 'Found', {'Location': redirect}, None)
        with patch.dict(os.environ, {'GH_TOKEN': 'host-test-only-token'}), \
                patch.object(asciiomium.urllib.request, 'build_opener', return_value=opener), \
                patch.object(asciiomium.urllib.request, 'urlopen', return_value=io.BytesIO(self.outer.read_bytes())) as storage:
            asciiomium.download(self.root / 'downloaded.zip', self.pinned)
        request = opener.open.call_args.args[0]
        self.assertEqual(request.get_header('Authorization'), 'Bearer host-test-only-token')
        self.assertEqual(storage.call_args.args, (redirect,))
        self.assertEqual(storage.call_args.kwargs, {'timeout': 30})


if __name__ == '__main__':
    unittest.main()
