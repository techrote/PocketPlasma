"""Exercise actual staged BrowserRuntime, with native Python emulating the browser dimensions."""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from tools.prepare import stage

class StudioTests(unittest.TestCase):
    def test_refuses_unmarked_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            sentinel=Path(tmp)/'important.txt'
            sentinel.write_text('retain')
            with self.assertRaises(ValueError):stage(Path(tmp))
            self.assertEqual(sentinel.read_text(),'retain')

    def test_real_donor_ansi_compositions_and_transience(self):
        with tempfile.TemporaryDirectory() as tmp:
            site=Path(tmp)/'site'
            stage(site)
            sys.path.insert(0,str(site))
            try:
                spec=importlib.util.spec_from_file_location('pocket_staged_plasma',site/'plasma.py')
                plasma=importlib.util.module_from_spec(spec)
                spec.loader.exec_module(plasma)
                plasma.RUNNING_IN_BROWSER=True
                frames=set()
                for mode in range(12):
                    runtime=plasma.BrowserRuntime(36,24,False)
                    config=dict(runtime.cfg)
                    runtime.pocket_set_composition(mode,1.,1.)
                    runtime.pocket_set_motion(.3,-.4,.1,.5)
                    for n in range(20):
                        frame=runtime.step(n*.04)
                    self.assertIn('\x1b[48;2;',frame)
                    self.assertEqual(frame.count('\r\n'),23)
                    self.assertEqual(runtime.cfg,config)
                    self.assertEqual(runtime.pocket_mode,mode)
                    self.assertEqual(runtime.pocket_blend,1.)
                    frames.add(frame)
                self.assertEqual(len(frames),12)
                self.assertRaises(ValueError,runtime.pocket_set_composition,99,1.,1.)
                self.assertRaises(ValueError,runtime.pocket_set_motion,float('nan'),0,0,0)
            finally:
                sys.path.remove(str(site))
                sys.modules.pop('plasma_config_gen',None)
