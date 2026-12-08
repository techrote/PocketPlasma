"""Custody checks for original notices, with explicit synthetic SDK inputs."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from tools.firmware_notices import collect_notices


class FirmwareNoticeTests(unittest.TestCase):
    def inputs(self, root):
        idf, build, managed = (root / name for name in ('idf', 'build', 'managed'))
        selected = idf / 'components' / 'selected'
        selected.mkdir(parents=True)
        (idf / 'components' / 'unused').mkdir()
        (idf / 'LICENSE').write_bytes(b'Original SDK notice\r\n')
        (idf / 'LICENSES').mkdir()
        (idf / 'LICENSES' / 'Apache.txt').write_bytes(b'Original SDK-root nested notice\n')
        (selected / 'LICENSE').write_bytes(b'Distinct component notice\r\n')
        (selected / 'README.md').write_text('not a notice')
        (idf / 'components' / 'unused' / 'LICENSE').write_text('not part of this build')
        (managed / 'owner__usb' / 'LICENSES').mkdir(parents=True)
        (managed / 'owner__usb' / 'COPYING').write_bytes(b'Original managed notice\n')
        (managed / 'owner__usb' / 'LICENSES' / 'BSD.txt').write_bytes(b'Original nested notice\n')
        (build / 'bootloader').mkdir(parents=True)
        # IDF 6.1 appends the empty optional test-component list before JSON
        # serialization, leaving an empty final element in normal builds.
        metadata = json.dumps({'build_component_paths': [str(selected), '']})
        (build / 'project_description.json').write_text(metadata)
        (build / 'bootloader' / 'project_description.json').write_text(metadata)
        return idf, build, managed

    def test_namespaces_preserve_original_bytes_and_only_selected_sdk_components(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idf, build, managed = self.inputs(root)
            out = root / 'notices'
            hashes = collect_notices(idf, build, managed, out)
            expected = {
                'esp-idf/LICENSE': b'Original SDK notice\r\n',
                'esp-idf/LICENSES/Apache.txt': b'Original SDK-root nested notice\n',
                'esp-idf/components/selected/LICENSE': b'Distinct component notice\r\n',
                'managed-components/owner__usb/COPYING': b'Original managed notice\n',
                'managed-components/owner__usb/LICENSES/BSD.txt': b'Original nested notice\n',
            }
            self.assertEqual(set(hashes), set(expected) | {'INDEX.json'})
            for name, payload in expected.items():
                self.assertEqual((out / name).read_bytes(), payload)
                self.assertEqual(hashes[name], hashlib.sha256(payload).hexdigest())
            index = json.loads((out / 'INDEX.json').read_bytes())
            self.assertEqual(index['managed_components'], ['owner__usb'])
            self.assertEqual(index['sdk_components'], ['components/selected'])
            self.assertEqual(index['project_descriptions'], ['project_description.json', 'bootloader/project_description.json'])
            self.assertEqual(index['empty_component_entries_ignored'], {
                'project_description.json': 1, 'bootloader/project_description.json': 1})
            self.assertEqual(set(index['files']), set(expected))

    def test_nonempty_relative_component_path_is_still_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idf, build, managed = self.inputs(root)
            (build / 'project_description.json').write_text(json.dumps({
                'build_component_paths': [str(idf / 'components' / 'selected'), '../other', '']}))
            with self.assertRaisesRegex(ValueError, 'must be absolute'):
                collect_notices(idf, build, managed, root / 'notices')

    def test_notice_symlink_cannot_copy_unrelated_files_outside_the_build_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idf, build, managed = self.inputs(root)
            outside = root / 'unrelated.txt'
            outside.write_text('must not be copied')
            link = managed / 'owner__usb' / 'NOTICE'
            try:
                link.symlink_to(outside)
            except OSError:
                self.skipTest('host account cannot create symlinks')
            with self.assertRaisesRegex(ValueError, 'escapes its source root'):
                collect_notices(idf, build, managed, root / 'notices')


if __name__ == '__main__':
    unittest.main()
