# PocketPlasma: staged adapter, never a modification of the pinned donor.
# BrowserRuntime owns configuration, hotkeys, LUTs, Energy and ANSI presentation.
from array import array as _pocket_array

_original_effective_energy = BrowserRuntime._effective_energy_values
_original_step = BrowserRuntime.step
_original_render = render
_original_metrics_json = BrowserRuntime.metrics_json
_pocket_context = None
_POCKET_CACHE_CELLS = 65536
_POCKET_TRANSITION_SECONDS = .45


def _pocket_number(value):
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def _pocket_set_motion(self, x, y, twist, magnitude):
    values = (x, y, twist, magnitude)
    if not all(_pocket_number(v) and -1 <= v <= 1 for v in values) or magnitude < 0:
        raise ValueError('invalid PocketPlasma motion')
    self.pocket_motion = tuple(float(v) for v in values)


def _pocket_set_composition(self, mode, intensity, scale):
    if isinstance(mode, bool) or not isinstance(mode, int) or not 0 <= mode < 12:
        raise ValueError('composition')
    if not all(_pocket_number(v) for v in (intensity, scale)):
        raise ValueError('composition parameters')
    if not 0 <= intensity <= 2 or not .5 <= scale <= 2:
        raise ValueError('composition bounds')
    self.pocket_target = (mode, float(intensity), float(scale))


def _pocket_command(self, key):
    """Run one explicit UI/device action without borrowing keyboard ownership.

    Calling the donor dispatcher preserves LUT persistence and randomize/undo
    semantics. It cannot leave a held key behind, or release a real held key.
    """
    if key not in ('I', 'K', 'P'):
        raise ValueError('unsupported PocketPlasma command')
    self._reload_external_config()
    before = (dict(self.cfg), list(self.palette_colors), self.selected_preset)
    selected, colors, random_slot, dirty = _dispatch_hotkeys(
        self.cfg, self.palette_colors, self.selected_preset,
        lambda vk, now: (vk == ord(key), False), lambda vk: False,
        time.perf_counter(), parameter_factor=self._web_parameter_factor,
        action_callback=self._handle_hotkey_action)
    self.selected_preset = selected
    if colors is not None:
        self.palette_colors = colors
        self.palette = compile_palette(colors)
        self._mark_lut_state_dirty()
    if random_slot is not None:
        self.random_history.append(before)
        self.random_history = self.random_history[-2:]
        self.last_random_slot = random_slot
    if dirty or colors is not None:
        self._persistence_dirty = True


def _pocket_effective_energy(self, elapsed):
    values = _original_effective_energy(self, elapsed)
    x, y, twist, magnitude = getattr(self, 'pocket_motion', (0., 0., 0., 0.))
    _, intensity, _ = getattr(self, 'pocket_target', (0, 1., 1.))
    values['fx'] += .14 * x * intensity
    values['fy'] += .14 * y * intensity
    values['hue_shift'] += 28. * twist * intensity
    values['rad'] += .035 * magnitude * intensity
    values['speed'] += .16 * twist * intensity
    return values


class _PocketGrid:
    """One replaceable geometry cache. Never accumulate old sizes or motion poses."""
    def __init__(self, key):
        self.key = key
        self.cols, self.rows, sx, sy, dx, dy = key
        self.xs = tuple((2 * (x + .5) / self.cols - 1) * sx + dx for x in range(self.cols))
        self.ys = tuple((2 * (y + .5) / self.rows - 1) * sy + dy for y in range(self.rows))
        self.cacheable = self.cols * self.rows <= _POCKET_CACHE_CELLS
        self.polar = None
        self.extra_key = None
        self.extra = None

    def polar_row(self, y):
        if self.polar is None and self.cacheable:
            self.polar = (
                _pocket_array('d', (math.hypot(x, y) for y in self.ys for x in self.xs)),
                _pocket_array('d', (math.atan2(y, x) for y in self.ys for x in self.xs)))
        if self.polar is not None:
            start = y * self.cols
            return tuple(values[start:start + self.cols] for values in self.polar)
        v = self.ys[y]
        return ([math.hypot(x, v) for x in self.xs], [math.atan2(v, x) for x in self.xs])

    def static_rows(self, key, functions):
        if not self.cacheable:
            return None
        if self.extra_key != key:
            self.extra_key = key
            self.extra = tuple(_pocket_array('d', (fn(x, y) for y in self.ys for x in self.xs))
                               for fn in functions)
        return self.extra


def _pocket_rows(runtime, mode, grid, t, fx, fy, rad, scale, mx, my, twist, magnitude):
    """Dispatch once per frame; keep invariant trigonometry outside the cell loop."""
    s, c, hypot = math.sin, math.cos, math.hypot
    cols, rows = grid.cols, grid.rows
    xs, ys = grid.xs, grid.ys
    if mode == 0:
        # Same mathematical field and ANSI indices as the pinned donor at scale=1.
        # Scaling about the centre also makes Studio's scale control work here.
        cx, cy = cols / 2, rows / 2
        px = tuple((x - cx) * scale + cx for x in range(cols))
        py = tuple((y - cy) * scale + cy for y in range(rows))
        sx = tuple(s(x * fx + t) for x in px)
        sy = tuple(s(y * fy - t * 1.2) for y in py)
        diagonal = tuple(s(((xy - cx - cy) * scale + cx + cy) * .25 + t * .6)
                         for xy in range(cols + rows - 1))
        cached = getattr(runtime, 'pocket_original_radius', None)
        if cached is None or cached[0] != (cols, rows):
            radii = (_pocket_array('d', (hypot(x - cx, y - cy)
                                       for y in range(rows) for x in range(cols)))
                     if cols * rows <= _POCKET_CACHE_CELLS else None)
            cached = runtime.pocket_original_radius = ((cols, rows), radii)
        radii = cached[1]

        def original_row(y):
            r = (radii[y * cols:(y + 1) * cols] if radii is not None
                 else (hypot(x - cx, y - cy) for x in range(cols)))
            return [(sx[x] + sy[y] + diagonal[x + y] + s(distance * scale * rad - t)) / 4
                    for x, distance in enumerate(r)]
        return original_row
    if mode == 1:
        sx = tuple(s(8 * x + 2 * t + 3 * my) for x in xs)
        sy = tuple(s(5 * y - 1.4 * t + 2 * mx) for y in ys)
        return lambda y: [(sx[i] + sy[y] + s(7 * (x + ys[y]) + t)) / 3 for i, x in enumerate(xs)]
    if mode == 2:
        warp_x = tuple(2 * c(4 * x - t) for x in xs)
        warp_y = tuple(2 * s(4 * y + t) for y in ys)
        return lambda y: [c(9 * x + warp_y[y]) * c(9 * ys[y] + warp_x[i]) for i, x in enumerate(xs)]
    if mode == 3:
        def vortex_row(y):
            radii, angles = grid.polar_row(y)
            return [(s(5 * a - 10 * r + 2 * t + twist * 3) + s(19 * r - t)) / 2
                    for r, a in zip(radii, angles)]
        return vortex_row
    if mode == 4:
        def kaleidoscope_row(y):
            radii, angles = grid.polar_row(y)
            return [s(11 * r - 2 * t + 4 * c((6 + 2 * magnitude) * a + twist))
                    for r, a in zip(radii, angles)]
        return kaleidoscope_row
    if mode == 5:
        cr, ci = -.72 + .12 * mx, .24 + .12 * my + .03 * s(t)
        julia_x = tuple(x * .85 for x in xs)

        def julia_row(y):
            values = []
            for x in julia_x:
                zx, zy, n = x, ys[y] * .85, 0
                while n < 9 and zx * zx + zy * zy < 4:
                    zx, zy = zx * zx - zy * zy + cr, 2 * zx * zy + ci
                    n += 1
                values.append(2 * n / 9 - 1)
            return values
        return julia_row
    if mode == 6:
        distances = grid.static_rows((6, mx, my), (
            lambda x, y: hypot(x - .45 * mx, y - .45 * my),
            lambda x, y: hypot(x + .5, y - .3)))

        def ripple_row(y):
            if distances is None:
                return [(s(18 * hypot(x - .45 * mx, ys[y] - .45 * my) - 2 * t)
                         + s(16 * hypot(x + .5, ys[y] - .3) + t)) / 2 for x in xs]
            start = y * cols
            return [(s(18 * r1 - 2 * t) + s(16 * r2 + t)) / 2
                    for r1, r2 in zip(distances[0][start:start + cols], distances[1][start:start + cols])]
        return ripple_row
    if mode == 7:
        tx, ty = .4 * c(t), .4 * s(t)
        stationary = grid.static_rows((7, mx, my), (lambda x, y: 2 / (.15 + hypot(x + .4 * mx, y + .4 * my)),))

        def lens_row(y):
            if stationary is None:
                return [s(2 / (.15 + hypot(x - tx, ys[y] - ty))
                          + 2 / (.15 + hypot(x + .4 * mx, ys[y] + .4 * my)) - t) for x in xs]
            values = stationary[0]
            start = y * cols
            return [s(2 / (.15 + hypot(x - tx, ys[y] - ty)) + values[start + i] - t)
                    for i, x in enumerate(xs)]
        return lens_row
    if mode == 8:
        warp_x = tuple(3 * c(5 * x - t) for x in xs)
        warp_y = tuple(3 * s(7 * y + t) for y in ys)
        return lambda y: [s(12 * x + warp_y[y] + 2 * s(4 * x - 4 * ys[y] - t))
                          * c(9 * ys[y] + warp_x[i]) for i, x in enumerate(xs)]
    if mode == 9:
        warp_x = tuple(4 * c(6 * x + t) for x in xs)
        warp_y = tuple(4 * c(6 * y - t) for y in ys)
        return lambda y: [(s(13 * x + warp_y[y]) + s(12 * ys[y] + warp_x[i])) / 2
                          for i, x in enumerate(xs)]
    if mode == 10:
        def filament_row(y):
            radii, angles = grid.polar_row(y)
            return [s(23 * r + 5 * s(7 * a + t) + 2 * s(3 * a - 2 * t)) * c(3 * r - t)
                    for r, a in zip(radii, angles)]
        return filament_row
    warp_x = tuple(4 * s(5 * x + t) + 2 * c(8 * x - 3 * t) for x in xs)
    envelope_x = tuple(c(2 * x + twist) for x in xs)
    return lambda y: [s(10 * ys[y] + warp_x[i]) * envelope_x[i] for i in range(cols)]


def _pocket_render(t, palette, hue_shift=0., fx=.35, fy=.45, rad=.6,
                   frame_time=None, synchronized_output=True):
    runtime = _pocket_context
    if runtime is None:
        return _original_render(t, palette, hue_shift, fx, fy, rad, frame_time, synchronized_output)
    target, intensity, scale = getattr(runtime, 'pocket_target', (0, 1., 1.))
    if frame_time is None:
        frame_time = time.perf_counter()
    previous = getattr(runtime, 'pocket_clock', frame_time)
    dt = max(0., min(.25, frame_time - previous))
    runtime.pocket_clock = frame_time
    # Integrate rate; changing twist must never multiply the entire wall clock.
    phase = (getattr(runtime, 'pocket_phase', 0.) + dt * hue_shift / 360.) % 1.
    runtime.pocket_phase = phase
    scale_now = getattr(runtime, 'pocket_scale', 1.)
    scale_now += (scale - scale_now) * (1 - math.exp(-dt / .12))
    if abs(scale - scale_now) < 1e-9:
        scale_now = scale
    runtime.pocket_scale = scale_now
    cols, rows = get_plasmaterm_size()
    mx, my, twist, mag = (v * intensity for v in getattr(runtime, 'pocket_motion', (0., 0., 0., 0.)))
    # Existing keybed/Energy frequency and radius controls now affect custom
    # compositions too. The transform is bounded; cfg/preset values are untouched.
    radial_scale = 2 ** max(-4., min(4., rad - .6))
    sx = scale_now * radial_scale * 2 ** max(-4., min(4., fx - .35))
    sy = scale_now * radial_scale * 2 ** max(-4., min(4., fy - .45))
    key = (cols, rows, sx, sy, .2 * mx, .2 * my)
    grid = getattr(runtime, 'pocket_grid', None)
    if grid is None or grid.key != key:
        grid = runtime.pocket_grid = _PocketGrid(key)

    def field(mode):
        return _pocket_rows(runtime, mode, grid, t, fx, fy, rad, scale_now, mx, my, twist, mag)

    old = getattr(runtime, 'pocket_mode', 0)
    previous_mode = getattr(runtime, 'pocket_previous_mode', old)
    blend = min(1., getattr(runtime, 'pocket_blend', 1.) + dt / _POCKET_TRANSITION_SECONDS)
    frozen = getattr(runtime, 'pocket_frozen', None)
    if frozen is not None and frozen[0] != (cols, rows):
        frozen = None
    if target != old:
        if blend < 1. and cols * rows <= _POCKET_CACHE_CELLS:
            # A rapid second selection starts from the visible scalar mixture,
            # not whichever old mode happened to exceed half its crossfade.
            incoming = field(old)
            outgoing = field(previous_mode) if frozen is None else None
            values = _pocket_array('d')
            for y in range(rows):
                a = frozen[1][y * cols:(y + 1) * cols] if frozen is not None else outgoing(y)
                values.extend(v * blend + u * (1 - blend) for u, v in zip(a, incoming(y)))
            frozen = ((cols, rows), values)
        else:
            previous_mode = old if blend >= .5 else previous_mode
            frozen = None
        old, blend = target, 0.
    if blend >= 1.:
        frozen = None
    runtime.pocket_mode, runtime.pocket_previous_mode, runtime.pocket_blend = old, previous_mode, blend
    runtime.pocket_frozen = frozen
    current = field(old)
    previous_field = field(previous_mode) if blend < 1. and frozen is None else None
    n = len(palette)
    offset = int(phase * n) % n
    lines = []
    for y in range(rows):
        values = current(y)
        if blend < 1.:
            source = frozen[1][y * cols:(y + 1) * cols] if frozen is not None else previous_field(y)
            values = (v * blend + u * (1 - blend) for u, v in zip(source, values))
        row, last, run = [], -1, 0
        for value in values:
            idx = int((value + 1) * .5 * n)
            idx = 0 if idx < 0 else n - 1 if idx >= n else idx
            idx = (idx + offset) % n
            if idx != last:
                if run:
                    row.append(' ' * run)
                row.append(palette[idx])
                last, run = idx, 1
            else:
                run += 1
        row.append(' ' * run)
        lines.append(''.join(row))
    frame = '\x1b[H' + '\r\n'.join(lines) + '\x1b[0m'
    return '\x1b[?2026h' + frame + '\x1b[?2026l' if synchronized_output else frame


def _pocket_step(self, frame_time=None):
    global _pocket_context
    if frame_time is None:
        frame_time = time.perf_counter()
    if not _pocket_number(frame_time):
        raise ValueError('frame time must be finite')
    # The existing worker can be suspended in a background tab. Bound the first
    # resumed integration step so field motion and Energy do not leap minutes.
    if self.last_frame_time is not None:
        if frame_time < self.last_frame_time:
            frame_time = self.last_frame_time
        elif frame_time - self.last_frame_time > .25:
            self.last_frame_time = frame_time - .25
    previous = _pocket_context
    _pocket_context = self
    try:
        return _original_step(self, frame_time)
    finally:
        _pocket_context = previous


def _pocket_metrics_json(self):
    result = json.loads(_original_metrics_json(self))
    grid = getattr(self, 'pocket_grid', None)
    result['pocket'] = {
        'mode': getattr(self, 'pocket_mode', 0),
        'target': getattr(self, 'pocket_target', (0, 1., 1.))[0],
        'blend': getattr(self, 'pocket_blend', 1.),
        'scale': getattr(self, 'pocket_scale', 1.),
        'geometryCells': grid.cols * grid.rows if grid is not None and grid.cacheable else 0,
        'cacheCellLimit': _POCKET_CACHE_CELLS,
    }
    return json.dumps(result)


BrowserRuntime.pocket_set_motion = _pocket_set_motion
BrowserRuntime.pocket_set_composition = _pocket_set_composition
BrowserRuntime.pocket_command = _pocket_command
BrowserRuntime._effective_energy_values = _pocket_effective_energy
BrowserRuntime.step = _pocket_step
BrowserRuntime.metrics_json = _pocket_metrics_json
render = _pocket_render
