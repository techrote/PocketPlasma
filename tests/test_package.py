"""End-to-end packaging fixtures; the tiny runtime fixture is never executable."""
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path
from unittest.mock import patch

from tools import package_windows
from tools.prepare import ROOT
from tools.verify_package import verify


class PackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.repository = cls.root / 'repository with spaces'
        cls.repository.mkdir()
        for name in ('tools', 'web', 'vendor', 'docs', 'firmware', 'tests'):
            shutil.copytree(ROOT / name, cls.repository / name,
                            ignore=shutil.ignore_patterns('__pycache__', '*.pyc', 'build', 'managed_components'))
        shutil.copyfile(ROOT / 'README.md', cls.repository / 'README.md')
        (cls.repository / 'tracked.txt').write_text('committed source')
        (cls.repository / 'line-endings.txt').write_bytes(b'first line\nsecond line\n')
        (cls.repository / 'substituted.txt').write_bytes(b'$Format:%H$\n')
        (cls.repository / 'retained.txt').write_bytes(b'Complete corresponding source includes this blob.\n')
        (cls.repository / '.gitattributes').write_text('substituted.txt export-subst\nretained.txt export-ignore\n')
        def git(*args):
            return subprocess.check_output(['git', '-C', str(cls.repository), *args], stderr=subprocess.DEVNULL)
        git('init', '-q')
        git('add', '.')
        git('-c', 'user.name=Package fixture', '-c', 'user.email=fixture@example.invalid',
            '-c', 'commit.gpgsign=false', 'commit', '-qm', 'Controlled source fixture')
        cls.source = git('rev-parse', 'HEAD').decode().strip()
        cls.source_tree = git('rev-parse', 'HEAD^{tree}').decode().strip()
        (cls.repository / 'tracked.txt').write_text('uncommitted source must not leak')
        (cls.repository / 'untracked.txt').write_text('untracked source must not leak')
        cls.runtime = cls.root / 'fake-python.zip'
        with zipfile.ZipFile(cls.runtime, 'w') as archive:
            tag = 'python' + package_windows.PYTHON_ABI
            for name in ('python.exe', tag + '.dll', tag + '.zip', tag + '._pth', 'LICENSE.txt'):
                archive.writestr(name, b'NONEXECUTABLE HOST TEST FIXTURE')
        cls.runtime_hash = hashlib.sha256(cls.runtime.read_bytes()).hexdigest()
        with patch.object(package_windows, 'ROOT', cls.repository), \
                patch.object(package_windows, 'PYTHON_SHA256', cls.runtime_hash), \
                patch.object(package_windows, 'PYTHON_BYTES', cls.runtime.stat().st_size):
            cls.first = cls.root / 'first.zip'
            cls.second = cls.root / 'second.zip'
            package_windows.package(cls.runtime, cls.first, cls.source)
            package_windows.package(cls.runtime, cls.second, cls.source)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_identical_inputs_make_identical_verifiable_archives(self):
        self.assertEqual(self.first.read_bytes(), self.second.read_bytes())
        result = verify(self.first, self.source)
        self.assertEqual(result['source'], self.source)
        self.assertFalse(result['local_assets'])
        self.assertIn(hashlib.sha256(self.first.read_bytes()).hexdigest(), self.first.with_suffix('.zip.sha256').read_text())
        self.assertTrue(verify(self.first, self.source, self.repository)['source_verified'])

    def test_bundle_contains_complete_committed_source_and_launcher(self):
        with zipfile.ZipFile(self.first) as archive:
            names = set(archive.namelist())
            self.assertEqual(archive.read('PocketPlasma/source/tracked.txt'), b'committed source')
            self.assertNotIn('PocketPlasma/source/untracked.txt', names)
            self.assertFalse(any('__pycache__' in name or name.endswith('.pyc') for name in names))
            for name in ('000PLAY.bat', 'Launch.cmd', 'Verify.cmd', 'source/tools/prepare.py',
                         'source/firmware/main/app_main.c', 'source/vendor/plasmaterm/LICENSE',
                         'source/tests/test_package.py'):
                self.assertIn('PocketPlasma/' + name, names)
            provenance = json.loads(archive.read('PocketPlasma/site/POCKETPLASMA_PROVENANCE.json'))
            self.assertEqual(provenance['integration_sha'], self.source)
            self.assertEqual(provenance['integration_tree'], self.source_tree)
            self.assertFalse(provenance['integration_dirty'])
            build = json.loads(archive.read('PocketPlasma/BUILD.json'))
            self.assertEqual(build['staging_python']['flags'], ['-I', '-S', '-B'])
            self.assertEqual(build['build_git_resolution'], 'inherited build-host PATH')

    def test_verifier_detects_tampering_missing_extra_and_wrong_source(self):
        with self.assertRaisesRegex(ValueError, 'source mismatch'):
            verify(self.first, 'b' * 40)
        with tempfile.TemporaryDirectory() as tmp:
            with zipfile.ZipFile(self.first) as archive:
                archive.extractall(tmp)
            root = Path(tmp) / 'PocketPlasma'
            verify(root, self.source)
            target = root / 'launch.py'
            original = target.read_bytes()
            target.write_bytes(original + b'\n# changed\n')
            with self.assertRaisesRegex(ValueError, 'content mismatch'):
                verify(root)
            target.write_bytes(original)
            (root / 'extra.txt').write_text('untracked')
            with self.assertRaisesRegex(ValueError, 'file list'):
                verify(root)
            (root / 'extra.txt').unlink()
            target.unlink()
            with self.assertRaisesRegex(ValueError, 'file list'):
                verify(root)

    def test_uncommitted_packager_cannot_claim_committed_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            copied = self.repository / 'tools' / 'package_windows.py'
            original = copied.read_bytes()
            try:
                copied.write_bytes(original + b'\n# uncommitted tool\n')
                with patch.object(package_windows, 'ROOT', self.repository):
                    with self.assertRaisesRegex(ValueError, 'differ from --source'):
                        package_windows.export_source(Path(tmp), self.source)
            finally:
                copied.write_bytes(original)

    def test_source_export_ignores_checkout_conversions_and_archive_substitution(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(package_windows, 'ROOT', self.repository):
            subprocess.run(['git', '-C', str(self.repository), 'config', 'core.autocrlf', 'true'], check=True)
            try:
                export = Path(tmp)
                package_windows.export_source(export, self.source)
                self.assertEqual((export / 'line-endings.txt').read_bytes(), b'first line\nsecond line\n')
                self.assertEqual((export / 'substituted.txt').read_bytes(), b'$Format:%H$\n')
                self.assertEqual((export / 'retained.txt').read_bytes(), b'Complete corresponding source includes this blob.\n')
                for entry in subprocess.check_output(['git', '-C', str(self.repository), 'ls-tree', '-rz', self.source]).split(b'\0'):
                    if not entry:
                        continue
                    metadata, name = entry.split(b'\t', 1)
                    object_id = metadata.split()[2].decode()
                    content = (export / name.decode()).read_bytes()
                    self.assertEqual(hashlib.sha1(b'blob ' + str(len(content)).encode() + b'\0' + content).hexdigest(), object_id)
            finally:
                subprocess.run(['git', '-C', str(self.repository), 'config', '--unset', 'core.autocrlf'], check=True)

    def test_source_repo_gate_detects_newlines_after_outer_manifest_is_regenerated(self):
        with tempfile.TemporaryDirectory() as tmp:
            with zipfile.ZipFile(self.first) as archive:
                archive.extractall(tmp)
            root = Path(tmp) / 'PocketPlasma'
            target = root / 'source' / 'line-endings.txt'
            target.write_bytes(target.read_bytes().replace(b'\n', b'\r\n'))
            manifest = json.loads((root / 'MANIFEST.json').read_text())
            manifest['files']['source/line-endings.txt'] = {
                'bytes': target.stat().st_size, 'sha256': hashlib.sha256(target.read_bytes()).hexdigest(),
            }
            (root / 'MANIFEST.json').write_text(json.dumps(manifest))
            verify(root, self.source)  # Self-consistency alone cannot detect this.
            with self.assertRaisesRegex(ValueError, 'literal Git blob: line-endings.txt'):
                verify(root, self.source, self.repository)

    def test_exported_stager_cannot_import_environment_startup_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            environment = Path(tmp)
            canary = environment / 'unexpected-startup-import.txt'
            (environment / 'sitecustomize.py').write_text(
                'import os\nfrom pathlib import Path\n'
                'Path(os.environ["POCKET_STAGE_IMPORT_CANARY"]).write_text("uncommitted startup module ran")\n')
            with patch.dict(os.environ, {'PYTHONPATH': str(environment), 'POCKET_STAGE_IMPORT_CANARY': str(canary)}), \
                    patch.object(package_windows, 'ROOT', self.repository), \
                    patch.object(package_windows, 'PYTHON_SHA256', self.runtime_hash), \
                    patch.object(package_windows, 'PYTHON_BYTES', self.runtime.stat().st_size):
                result = environment / 'isolated.zip'
                package_windows.package(self.runtime, result, self.source)
            self.assertFalse(canary.exists(), 'The source-exact stager imported an environment startup module')
            self.assertTrue(verify(result, self.source, self.repository)['source_verified'])

    def test_production_rejects_a_fake_python_runtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, 'pinned official'):
                package_windows.extract_python(self.runtime, Path(tmp) / 'runtime')

    def test_verifier_rejects_duplicate_and_parent_path_archive_members(self):
        for bad_name in ('PocketPlasma/../outside.txt', 'PocketPlasma/BUILD.json'):
            with tempfile.TemporaryDirectory() as tmp:
                damaged = Path(tmp) / 'bad.zip'
                shutil.copyfile(self.first, damaged)
                with warnings.catch_warnings(), zipfile.ZipFile(damaged, 'a') as archive:
                    warnings.simplefilter('ignore', UserWarning)
                    archive.writestr(bad_name, 'invalid')
                with self.assertRaisesRegex(ValueError, 'unsafe or duplicate'):
                    verify(damaged)


if __name__ == '__main__':
    unittest.main()
