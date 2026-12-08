import tempfile
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch
from tools import prepare
from tools.prepare import ROOT,stage

class StageTests(unittest.TestCase):
    def test_upstream_preservation_and_overlay(self):
        upstream=(ROOT/'vendor'/'plasmaterm'/'plasma.py').read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            destination=Path(tmp)/'site'
            meta=stage(destination)
            self.assertEqual(meta['sha'],'dfad2ddbdaa62438194a771ad4086ed1c2cfbff0')
            self.assertIn('POCKETPLASMA_STAGE_V1',(destination/'plasma.py').read_text())
            self.assertIn('pocket/controller.mjs',(destination/'web/index.html').read_text())
            self.assertIn('pocketMotion',(destination/'web/plasma-worker.js').read_text())
            self.assertEqual((ROOT/'vendor'/'plasmaterm'/'plasma.py').read_bytes(),upstream)
            self.assertTrue((destination/'web/pocket/controller.mjs').exists())
            self.assertTrue((destination/'LICENSE').exists())
    def test_refuses_unsafe_staging(self):
        with self.assertRaises(ValueError):stage(ROOT)

    def test_local_source_metadata_distinguishes_clean_dirty_and_parent_checkouts(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo=Path(tmp)/'repo';repo.mkdir()
            def git(*args):
                return subprocess.check_output(['git','-C',str(repo),*args],
                    text=True,stderr=subprocess.DEVNULL).strip()
            git('init')
            (repo/'source.txt').write_text('committed fixture')
            git('add','source.txt')
            git('-c','user.name=Pocket fixture','-c','user.email=fixture@example.invalid',
                'commit','-m','Fixture source')
            with patch.object(prepare,'ROOT',repo):
                clean=prepare.integration_provenance()
                self.assertEqual(clean,{'integration_sha':git('rev-parse','HEAD'),
                    'integration_tree':git('rev-parse','HEAD^{tree}'),'integration_dirty':False})
                (repo/'source.txt').write_text('edited fixture')
                dirty=prepare.integration_provenance()
                self.assertEqual(dirty['integration_sha'],clean['integration_sha'])
                self.assertTrue(dirty['integration_dirty'])
            copied=repo/'copied-application';copied.mkdir()
            with patch.object(prepare,'ROOT',copied):
                self.assertEqual(prepare.integration_provenance(),{})
