"""Actual staged-Python renderer and donor-command regressions, without WASM mocks."""
import copy
import json
import math
import re
import sys
import tempfile
import types
import unittest
import weakref
from pathlib import Path

from benchmark_renderer import ROOT, load_renderer


class RendererTests(unittest.TestCase):
    def setUp(self):
        self.plasma = load_renderer()
        self.tmp = tempfile.TemporaryDirectory()
        self.plasma.CONFIG_FILE = str(Path(self.tmp.name) / 'plasma.conf')
        self.vendor = str(ROOT / 'vendor/plasmaterm')
        sys.path.insert(0, self.vendor)
        self.palette = [f'\x1b[48;2;{i};{255-i};{(i*17)%256}m' for i in range(256)]

    def tearDown(self):
        sys.path.remove(self.vendor)
        self.tmp.cleanup()

    def state(self, mode=0, scale=1):
        return types.SimpleNamespace(
            pocket_target=(mode, 1., scale), pocket_mode=mode, pocket_previous_mode=mode,
            pocket_blend=1., pocket_scale=scale, pocket_motion=(.3, -.4, .1, .5),
            pocket_phase=.125, pocket_clock=0.)

    def render(self, state, t=1.37, now=0., **controls):
        self.plasma._pocket_context = state
        return self.plasma.render(t, self.palette, frame_time=now, synchronized_output=False, **controls)

    def test_original_formula_and_ansi_match_pinned_donor(self):
        for columns, rows in ((2, 2), (37, 24), (80, 30)):
            self.plasma.set_browser_terminal_size(columns, rows)
            for t, fx, fy, rad in ((0., .35, .45, .6), (.137, -.1, .75, .3), (-3., .5, .2, -.4)):
                state = self.state()
                expected = self.plasma._original_render(t, self.palette, 360., fx, fy, rad, .125, False)
                actual = self.render(state, t, fx=fx, fy=fy, rad=rad)
                self.assertEqual(actual, expected, (columns, rows, t))

    def test_scale_and_keybed_parameters_affect_every_composition(self):
        self.plasma.set_browser_terminal_size(36, 24)
        for mode in range(12):
            original = self.render(self.state(mode))
            self.assertNotEqual(original, self.render(self.state(mode, 1.5)), mode)
            for control in ({'fx': .65}, {'fy': .75}, {'rad': .9}):
                self.assertNotEqual(original, self.render(self.state(mode), **control), (mode, control))

    def test_interrupted_transition_starts_from_the_visible_mixture(self):
        self.plasma.set_browser_terminal_size(36, 24)
        state = self.state()
        self.render(state)
        state.pocket_target = (3, 1., 1.)
        self.render(state, now=.1)
        self.render(state, now=.25)
        expected_state = copy.deepcopy(state)
        expected = self.render(expected_state, now=.3)
        state.pocket_target = (8, 1., 1.)
        self.assertEqual(self.render(state, now=.3), expected)
        self.assertEqual(state.pocket_blend, 0.)
        self.assertIsNotNone(state.pocket_frozen)
        self.render(state, now=.55)
        self.render(state, now=.8)
        self.assertEqual(state.pocket_blend, 1.)
        self.assertIsNone(state.pocket_frozen)

    def test_resize_discards_old_snapshot_and_geometry_cache_is_bounded(self):
        self.plasma.set_browser_terminal_size(36, 24)
        state = self.state(3)
        self.render(state)
        old_grid = state.pocket_grid
        self.render(state)
        self.assertIs(state.pocket_grid, old_grid)
        state.pocket_target = (4, 1., 1.)
        self.render(state, now=.1)
        state.pocket_target = (5, 1., 1.)
        self.render(state, now=.15)
        self.assertIsNotNone(state.pocket_frozen)
        self.plasma.set_browser_terminal_size(40, 20)
        self.assertEqual(self.render(state, now=.2).count('\r\n'), 19)
        self.assertIsNone(state.pocket_frozen)
        self.assertIsNot(state.pocket_grid, old_grid)
        self.plasma.set_browser_terminal_size(257, 256)
        large = self.state(3)
        self.render(large)
        self.assertFalse(large.pocket_grid.cacheable)
        self.assertIsNone(large.pocket_grid.polar)
        self.assertIsNone(large.pocket_grid.extra)

    def test_background_gap_and_backwards_clock_do_not_jump_animation(self):
        runtime = self.plasma.BrowserRuntime(12, 8, False)
        runtime.configure_energy(True, 10, .5, -1, 1, 0, 1, 'sine')
        runtime.step(10)
        before_t, before_energy = runtime.t, runtime.energy_position
        runtime.step(610)
        self.assertAlmostEqual(runtime.t - before_t, .25 * 2 * runtime.cfg['speed'])
        self.assertAlmostEqual(runtime.energy_position - before_energy, .25 * .5)
        before_t, before_phase = runtime.t, runtime.pocket_phase
        runtime.step(609)
        self.assertEqual(runtime.t, before_t)
        self.assertEqual(runtime.pocket_phase, before_phase)

    def test_transient_motion_and_compositions_leave_saved_configuration_untouched(self):
        runtime = self.plasma.BrowserRuntime(12, 8, False)
        before = Path(self.plasma.CONFIG_FILE).read_bytes()
        cfg = dict(runtime.cfg)
        for index in range(12):
            runtime.pocket_set_motion(.5, -.6, .4, .9)
            runtime.pocket_set_composition(index, 2, 1.5)
            runtime.step(index * .1)
        self.assertEqual(cfg, runtime.cfg)
        self.assertEqual(before, Path(self.plasma.CONFIG_FILE).read_bytes())
        metrics = json.loads(runtime.metrics_json())
        self.assertEqual(metrics['pocket']['target'], 11)
        self.assertLessEqual(metrics['pocket']['geometryCells'], 65536)

    def test_explicit_palette_commands_work_without_keyboard_ownership(self):
        runtime = self.plasma.BrowserRuntime(12, 8, False)
        runtime.set_keyboard_ownership(False)
        first = runtime.cfg['active_lut']
        runtime.pocket_command('I')
        after = runtime.cfg['active_lut']
        self.assertNotEqual(after, first)
        self.assertFalse(runtime.keyboard.owned)
        runtime.pocket_command('I')
        self.assertEqual(runtime.cfg['active_lut'], str((int(after) + 1) % 10))
        runtime.pocket_command('K')
        self.assertEqual(runtime.cfg['active_lut'], after)
        self.assertIsInstance(runtime.consume_persistence_text(), str)
        self.assertIsInstance(runtime.consume_lut_state_json(), str)

    def test_explicit_commands_preserve_real_held_keys_and_randomize_undo(self):
        runtime = self.plasma.BrowserRuntime(12, 8, False)
        runtime.handle_key_event('down', 'W')
        down = set(runtime.keyboard._down)
        runtime.pocket_command('I')
        self.assertEqual(runtime.keyboard._down, down)
        runtime.handle_key_event('up', 'W')
        runtime.keyboard.clear()
        before_cfg, before_colors = dict(runtime.cfg), list(runtime.palette_colors)
        runtime.pocket_command('P')
        self.assertEqual(runtime.cfg['fps'], before_cfg['fps'])
        self.assertEqual(len(runtime.random_history), 1)
        self.assertTrue(runtime.undo_randomize())
        self.assertEqual(runtime.cfg, before_cfg)
        self.assertEqual(runtime.palette_colors, before_colors)

    def test_python_control_boundary_rejects_invalid_or_boolean_values(self):
        runtime = self.plasma.BrowserRuntime(12, 8, False)
        for args in ((True, 0, 0, 0), (0, 0, 0, -.1), (float('nan'), 0, 0, 0), (0, 0, 1.1, 0)):
            with self.assertRaises(ValueError): runtime.pocket_set_motion(*args)
        for args in ((True, 1, 1), (0, True, 1), (0, 1, float('inf')), (12, 1, 1)):
            with self.assertRaises(ValueError): runtime.pocket_set_composition(*args)
        with self.assertRaises(ValueError): runtime.pocket_command('Q')
        with self.assertRaises(ValueError): runtime.step(float('nan'))

    def test_control_corners_remain_finite_with_bounded_spatial_transforms(self):
        self.plasma.set_browser_terminal_size(16, 12)
        poses = ((-1, -1, -1, 0), (-1, 1, 1, 1), (1, -1, 1, 1), (1, 1, -1, 1))
        controls = ({}, {'fx': 1000., 'fy': -1000., 'rad': 1000., 'hue_shift': 360000.},
                    {'fx': -1000., 'fy': 1000., 'rad': -1000., 'hue_shift': -360000.})
        for mode in range(12):
            for scale in (.5, 2.):
                for intensity in (0., 2.):
                    for parameters in controls:
                        neutral = None
                        for pose in poses:
                            state = self.state(mode, scale)
                            state.pocket_target = (mode, intensity, scale)
                            state.pocket_motion = pose
                            frame = self.render(state, t=1e6, now=.25, **parameters)
                            plain = re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', frame)
                            self.assertEqual([len(line) for line in plain.split('\r\n')], [16] * 12)
                            for value in (state.pocket_phase, state.pocket_scale, state.pocket_blend,
                                          *state.pocket_grid.xs, *state.pocket_grid.ys):
                                self.assertTrue(math.isfinite(value), (mode, parameters, pose))
                            self.assertGreaterEqual(state.pocket_phase, 0)
                            self.assertLess(state.pocket_phase, 1)
                            self.assertLessEqual(max(map(abs, state.pocket_grid.xs + state.pocket_grid.ys)), 513)
                            if intensity == 0:
                                if neutral is None: neutral = frame
                                self.assertEqual(frame, neutral, (mode, scale, parameters))

    def test_energy_extremes_and_rapid_changes_release_obsolete_geometry(self):
        runtime = self.plasma.BrowserRuntime(16, 12, False)
        before = Path(self.plasma.CONFIG_FILE).read_bytes()
        config = dict(runtime.cfg)
        references = []
        waves = ('sine', 'smooth-triangle', 'loop-noise', 'wander-noise')
        for index in range(120):
            sign = 1 if index % 2 else -1
            runtime.configure_energy(True, 100, sign * 6, -1, 1, sign * 100, 31, waves[index % 4])
            runtime.pocket_set_motion(math.sin(index * .3), math.cos(index * .3), sign, index % 2)
            runtime.pocket_set_composition(index % 12, 2, .5 if index % 2 else 2)
            # Include actual long gaps while repeatedly interrupting transitions.
            runtime.step(index * .02 + (index // 17) * 600)
            references.append(weakref.ref(runtime.pocket_grid))
            self.assertTrue(all(reference() is None for reference in references[:-1]))
            self.assertTrue(all(math.isfinite(value) for value in (
                runtime.t, runtime.energy_position, runtime.energy_output,
                runtime.pocket_phase, runtime.pocket_scale, runtime.pocket_blend)))
            self.assertLessEqual(abs(runtime.energy_output), 200)
            self.assertGreaterEqual(runtime.pocket_scale, .5)
            self.assertLessEqual(runtime.pocket_scale, 2)
            if runtime.pocket_frozen is not None:
                self.assertEqual(len(runtime.pocket_frozen[1]), 16 * 12)
        self.assertEqual(config, runtime.cfg)
        self.assertEqual(before, Path(self.plasma.CONFIG_FILE).read_bytes())


if __name__ == '__main__':
    unittest.main()
