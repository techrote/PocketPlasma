# PocketPlasma v2: staged adapter, not an upstream modification.
# BrowserRuntime still owns config, hotkeys, palette compilation, timing and ANSI presentation.
_original_effective_energy = BrowserRuntime._effective_energy_values
_original_step = BrowserRuntime.step
_original_render = render
_pocket_context = None

def _pocket_set_motion(self, x, y, twist, magnitude):
    values = (x, y, twist, magnitude)
    if not all(isinstance(v, (int, float)) and math.isfinite(v) and -1 <= v <= 1 for v in values):
        raise ValueError('invalid PocketPlasma motion')
    self.pocket_motion = tuple(float(v) for v in values)

def _pocket_set_composition(self, mode, intensity, scale):
    if not isinstance(mode, int) or not 0 <= mode < 12:
        raise ValueError('composition')
    if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (intensity, scale)):
        raise ValueError('composition parameters')
    if not 0 <= intensity <= 2 or not .5 <= scale <= 2:
        raise ValueError('composition bounds')
    self.pocket_target = (mode, float(intensity), float(scale))

def _pocket_effective_energy(self, elapsed):
    values = _original_effective_energy(self, elapsed)
    x, y, twist, magnitude = getattr(self, 'pocket_motion', (0., 0., 0., 0.))
    _, intensity, _ = getattr(self, 'pocket_target', (0, 1., 1.))
    values['fx'] += .14*x*intensity
    values['fy'] += .14*y*intensity
    values['hue_shift'] += 28.*twist*intensity
    values['rad'] += .035*magnitude*intensity
    values['speed'] += .16*twist*intensity
    return values

def _pocket_field(mode, x, y, t, fx, fy, rad, mx, my, twist, magnitude):
    # Coordinates normalized to the actual terminal grid; bounded scalar fields.
    r = math.hypot(x, y)
    a = math.atan2(y, x)
    s = math.sin
    c = math.cos
    if mode == 1:
        return (s(8*x+2*t+3*my)+s(5*y-1.4*t+2*mx)+s(7*(x+y)+t))/3
    if mode == 2:
        return c(9*x+2*s(4*y+t))*c(9*y+2*c(4*x-t))
    if mode == 3:
        return (s(5*a-10*r+2*t+twist*3)+s(19*r-t))/2
    if mode == 4:
        return s(11*r-2*t+4*c((6+2*magnitude)*a+twist))
    if mode == 5:
        zx, zy = x*.85, y*.85
        cr, ci = -.72+.12*mx, .24+.12*my+.03*s(t)
        n = 0
        while n < 9 and zx*zx+zy*zy < 4:
            zx, zy = zx*zx-zy*zy+cr, 2*zx*zy+ci
            n += 1
        return 2*n/9-1
    if mode == 6:
        return (s(18*math.hypot(x-.45*mx,y-.45*my)-2*t)+s(16*math.hypot(x+.5,y-.3)+t))/2
    if mode == 7:
        # Analytic softened inverse-distance lenses, not particle dynamics.
        return s(2/(.15+math.hypot(x-.4*c(t),y-.4*s(t)))+2/(.15+math.hypot(x+.4*mx,y+.4*my))-t)
    if mode == 8:
        return s(12*x+3*s(7*y+t)+2*s(4*x-4*y-t))*c(9*y+3*c(5*x-t))
    if mode == 9:
        return (s(13*x+4*c(6*y-t))+s(12*y+4*c(6*x+t)))/2
    if mode == 10:
        return s(23*r+5*s(7*a+t)+2*s(3*a-2*t))*c(3*r-t)
    if mode == 11:
        return s(10*y+4*s(5*x+t)+2*c(8*x-3*t))*c(2*x+twist)
    return 0.

def _pocket_render(t, palette, hue_shift=0., fx=.35, fy=.45, rad=.6,
                   frame_time=None, synchronized_output=True):
    runtime = _pocket_context
    if runtime is None:
        return _original_render(t, palette, hue_shift, fx, fy, rad, frame_time, synchronized_output)
    target, intensity, scale = getattr(runtime, 'pocket_target', (0, 1., 1.))
    if frame_time is None:
        frame_time = time.perf_counter()
    previous = getattr(runtime, 'pocket_clock', frame_time)
    dt = max(0., min(.25, frame_time-previous))
    runtime.pocket_clock = frame_time
    # Integrate hue rate instead of multiplying a changing rate by absolute clock.
    phase = (getattr(runtime, 'pocket_phase', 0.)+dt*hue_shift/360.) % 1.
    runtime.pocket_phase = phase
    old = getattr(runtime, 'pocket_mode', 0)
    previous_mode = getattr(runtime, 'pocket_previous_mode', old)
    blend = getattr(runtime, 'pocket_blend', 1.)
    if target != old:
        # Finish the earlier blend before starting another transition.
        previous_mode = old if blend >= .5 else previous_mode
        old = target
        blend = 0.
    blend = min(1., blend+dt/.45)
    runtime.pocket_mode, runtime.pocket_previous_mode, runtime.pocket_blend = old, previous_mode, blend
    scale_now = getattr(runtime, 'pocket_scale', 1.)
    scale_now += (scale-scale_now)*(1-math.exp(-dt/0.12))
    runtime.pocket_scale = scale_now
    if target == 0 and blend >= 1.:
        # Use the actual upstream field and its compact ANSI output, with continuous phase.
        return _original_render(t,palette,360.,fx,fy,rad,phase,synchronized_output)
    cols, rows = get_plasmaterm_size()
    n = len(palette)
    offset = int(phase*n) % n
    mx,my,twist,mag = getattr(runtime,'pocket_motion',(0.,0.,0.,0.))
    mx,my,twist,mag = (v*intensity for v in (mx,my,twist,mag))
    def field(mode, x, y, u, v):
        if mode == 0:
            return (math.sin(x*fx+t)+math.sin(y*fy-t*1.2)+math.sin((x+y)*.25+t*.6)+math.sin(math.hypot(x-cols/2,y-rows/2)*rad-t))/4
        return _pocket_field(mode,u,v,t,fx,fy,rad,mx,my,twist,mag)
    lines=[]
    for y in range(rows):
        row=[];last=-1
        v=(2*(y+.5)/rows-1)*scale_now+.2*my
        for x in range(cols):
            u=(2*(x+.5)/cols-1)*scale_now+.2*mx
            value=field(old,x,y,u,v)
            if blend < 1.:
                value=value*blend+field(previous_mode,x,y,u,v)*(1-blend)
            idx=(max(0,min(n-1,int((value+1)*.5*n)))+offset)%n
            if idx!=last:
                row.append(palette[idx]);last=idx
            row.append(' ')
        lines.append(''.join(row))
    frame='\x1b[H'+'\r\n'.join(lines)+'\x1b[0m'
    return '\x1b[?2026h'+frame+'\x1b[?2026l' if synchronized_output else frame

def _pocket_step(self, frame_time=None):
    global _pocket_context
    previous=_pocket_context
    _pocket_context=self
    try:
        return _original_step(self,frame_time)
    finally:
        _pocket_context=previous

BrowserRuntime.pocket_set_motion = _pocket_set_motion
BrowserRuntime.pocket_set_composition = _pocket_set_composition
BrowserRuntime._effective_energy_values = _pocket_effective_energy
BrowserRuntime.step = _pocket_step
render = _pocket_render
