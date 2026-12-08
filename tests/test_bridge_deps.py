"""Portable dependency failure paths; wheel fixtures contain no third-party code."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from tools import bridge_deps
from tools.verify_package import SCHEMA, verify


class BridgeDependencyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cache = self.root / 'wheel cache with spaces'
        self.cache.mkdir()
        self.runtime = self.root / 'runtime'
        self.runtime.mkdir()
        (self.runtime / 'python313._pth').write_bytes(b'python313.zip\r\n.\r\n\r\n#import site\r\n')
        rows = {}
        for name, version, module in [('pyserial', '3.5', 'serial'), ('websockets', '15.0.1', 'websockets')]:
            filename = name + '-' + version + '-py3-none-any.whl'
            wheel = self.cache / filename
            with zipfile.ZipFile(wheel, 'w') as archive:
                archive.writestr(module + '/__init__.py', 'fixture = "qualification only"\n')
                archive.writestr(name + '-' + version + '.dist-info/LICENSE', 'Non-executable dependency fixture notice')
            rows[name] = {'version': version, 'filename': filename,
                          'url': 'https://files.pythonhosted.org/packages/fixture/' + filename,
                          'bytes': wheel.stat().st_size,
                          'sha256': hashlib.sha256(wheel.read_bytes()).hexdigest()}
        self.pinned = {'schema': 'pocketplasma-bridge-wheels-v1', 'packages': rows}
        self.lock = self.root / 'fixture.lock.json'
        self.lock.write_text(json.dumps(self.pinned))
        binding = patch.object(bridge_deps, 'LOCK_PATH', self.lock)
        binding.start()
        self.addCleanup(binding.stop)

    def test_matching_cache_is_offline_and_corruption_is_rejected(self):
        with patch.object(bridge_deps.urllib.request, 'urlopen', side_effect=AssertionError('network used')):
            bridge_deps.acquire(self.cache)
        self.assertEqual(bridge_deps.verify(self.cache), self.pinned)
        row = self.pinned['packages']['pyserial']
        (self.cache / row['filename']).write_bytes(b'X' * row['bytes'])
        with self.assertRaisesRegex(ValueError, 'differs from the source lock'):
            bridge_deps.verify(self.cache)

    def test_original_wheel_notices_and_isolated_zip_imports_are_retained(self):
        bridge_deps.install(self.cache, self.runtime)
        paths = (self.runtime / 'python313._pth').read_text().splitlines()
        self.assertNotIn('import site', paths)
        wheels = []
        for row in self.pinned['packages'].values():
            installed = self.runtime / 'wheels' / row['filename']
            self.assertEqual(installed.read_bytes(), (self.cache / row['filename']).read_bytes())
            self.assertIn('wheels/' + row['filename'], paths)
            wheels.append(str(installed))
        script = ('import sys; sys.path[:0] = ' + repr(wheels) + '; '
                  'import serial, websockets; '
                  'assert serial.fixture == websockets.fixture == "qualification only"; '
                  'assert ".whl" in serial.__file__ and ".whl" in websockets.__file__')
        subprocess.run([sys.executable, '-I', '-S', '-c', script], check=True, timeout=5)

    def test_install_cannot_widen_an_unexpected_embedded_search_path(self):
        (self.runtime / 'python313._pth').write_text('python313.zip\n.\nimport site\n')
        with self.assertRaisesRegex(ValueError, 'unexpected embedded Python search path'):
            bridge_deps.install(self.cache, self.runtime)

    def test_newer_embedded_python_keeps_the_same_isolated_wheel_imports(self):
        (self.runtime / 'python313._pth').unlink()
        paths = self.runtime / 'python314._pth'
        paths.write_bytes(b'python314.zip\r\n.\r\n\r\n#import site\r\n')
        bridge_deps.install(self.cache, self.runtime)
        active = [line for line in paths.read_text().splitlines() if line and not line.startswith('#')]
        self.assertEqual(active[:2], ['python314.zip', '.'])
        self.assertEqual(active[2:], ['wheels/' + row['filename'] for row in self.pinned['packages'].values()])

    def test_package_rejects_removed_wheels_and_widened_paths_after_rehashing(self):
        package = self.root / 'package'
        package.mkdir()
        self.runtime.rename(package / 'runtime')
        runtime = package / 'runtime'
        bridge_deps.install(self.cache, runtime)
        source_tools = package / 'source' / 'tools'
        source_tools.mkdir(parents=True)
        (source_tools / 'bridge.lock.json').write_text(json.dumps(self.pinned))
        (package / 'Bridge.cmd').write_text('REM non-executable package fixture')
        (package / 'BUILD.json').write_text(json.dumps({'source': 'a' * 40, 'bridge': self.pinned}))

        def regenerate_manifest():
            files = {path.relative_to(package).as_posix(): {
                'bytes': path.stat().st_size, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
            } for path in package.rglob('*') if path.is_file() and path.name != 'MANIFEST.json'}
            (package / 'MANIFEST.json').write_text(json.dumps({'schema': SCHEMA, 'files': files}))

        regenerate_manifest()
        self.assertTrue(verify(package)['portable_bridge'])
        wheel = runtime / 'wheels' / self.pinned['packages']['pyserial']['filename']
        original = wheel.read_bytes()
        wheel.unlink()
        regenerate_manifest()
        with self.assertRaisesRegex(ValueError, 'differs from its source lock'):
            verify(package)
        wheel.write_bytes(original)
        paths = runtime / 'python313._pth'
        paths.write_text(paths.read_text() + '\nimport site\n')
        regenerate_manifest()
        with self.assertRaisesRegex(ValueError, 'search path'):
            verify(package)

    def test_wheel_symlinks_and_unpinned_versions_are_rejected(self):
        row = self.pinned['packages']['pyserial']
        wheel = self.cache / row['filename']
        outside = self.root / 'outside.whl'
        outside.write_bytes(wheel.read_bytes())
        wheel.unlink()
        try:
            wheel.symlink_to(outside)
        except OSError:
            self.skipTest('Symlink creation is unavailable')
        with self.assertRaisesRegex(ValueError, 'differs from the source lock'):
            bridge_deps.verify(self.cache)
        self.pinned['packages']['pyserial']['version'] = '99.0'
        self.lock.write_text(json.dumps(self.pinned))
        with self.assertRaisesRegex(ValueError, 'invalid portable bridge wheel'):
            bridge_deps.lock()


if __name__ == '__main__':
    unittest.main()
