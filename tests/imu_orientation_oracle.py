"""Optional independent quaternion oracle for the host-compiled gravity filter.

This checks numerical body-axis coupling, not physical sensor axes or accuracy.
It needs a host C compiler capable of building a shared library; it is not an
additional CI job or a device/ESP-IDF build.
"""
import argparse
import ctypes
import hashlib
import json
import math
import os
import platform
import random
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED = 0x504C4153


class State(ctypes.Structure):
    _fields_ = [('valid', ctypes.c_bool), ('pitch', ctypes.c_float), ('roll', ctypes.c_float),
                ('x', ctypes.c_float), ('y', ctypes.c_float), ('z', ctypes.c_float)]


def multiply(a, b):
    """Hamilton product: world-from-body orientation followed by body rotation."""
    w, x, y, z = a
    v, p, q, r = b
    return (w*v - x*p - y*q - z*r,
            w*p + x*v + y*r - z*q,
            w*q - x*r + y*v + z*p,
            w*r + x*q - y*p + z*v)


def verify(source, compiler='cc', steps=20000):
    source = Path(source).resolve()
    command = shlex.split(compiler)
    flags = ['-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC']
    with tempfile.TemporaryDirectory(prefix='pocket-imu-oracle-') as tmp:
        directory = Path(tmp)
        for name in ('pocket_imu.c', 'pocket_imu.h'):
            shutil.copyfile(source / name, directory / name)
        (directory / 'layout.c').write_text('#include <stddef.h>\n#include "pocket_imu.h"\n'
                                           'size_t pp_oracle_state_size(void){return sizeof(pp_imu_state_t);}\n', encoding='utf-8')
        library = directory / ('imu.dll' if os.name == 'nt' else 'imu.so')
        subprocess.run(command + flags + [str(directory / 'pocket_imu.c'), str(directory / 'layout.c'), '-lm', '-o', str(library)], check=True)
        compiled = ctypes.CDLL(str(library))
        compiled.pp_oracle_state_size.restype = ctypes.c_size_t
        if compiled.pp_oracle_state_size() != ctypes.sizeof(State):
            raise RuntimeError('oracle requires the gravity-vector pp_imu_state_t layout')
        compiled.pp_imu_reset.argtypes = [ctypes.POINTER(State)]
        compiled.pp_imu_reset.restype = None
        compiled.pp_imu_update.argtypes = [ctypes.POINTER(State)] + [ctypes.c_float]*7 + [ctypes.POINTER(ctypes.c_float)]
        compiled.pp_imu_update.restype = ctypes.c_bool
        state, magnitude = State(), ctypes.c_float()
        compiled.pp_imu_reset(ctypes.byref(state))
        if not compiled.pp_imu_update(ctypes.byref(state), 0, 0, 1, 0, 0, 0, .02, ctypes.byref(magnitude)):
            raise AssertionError('gravity initialization failed')
        rng, orientation = random.Random(SEED), (1., 0., 0., 0.)
        max_error, max_norm_error, untrusted = 0., 0., 0
        for index in range(steps):
            dt = rng.uniform(.005, .04)
            rates = [rng.uniform(-250, 250) for _ in range(3)]
            speed = math.sqrt(sum(value*value for value in rates))
            half = math.radians(speed) * dt / 2
            delta = (math.cos(half), *[value/speed*math.sin(half) for value in rates])
            orientation = multiply(orientation, delta)
            norm = math.sqrt(sum(value*value for value in orientation))
            orientation = tuple(value/norm for value in orientation)
            w, x, y, z = orientation
            # Third row of the world-from-body rotation matrix: world gravity
            # expressed in body coordinates. This is independent of Rodrigues.
            gravity = (2*(x*z - w*y), 2*(y*z + w*x), 1 - 2*(x*x + y*y))
            if index % 1000 < 250:
                measured = (0., 2., 0.)
                untrusted += 1
            else:
                measured = gravity
            if not compiled.pp_imu_update(ctypes.byref(state), *measured, *rates, dt, ctypes.byref(magnitude)):
                raise AssertionError(f'valid synthetic update rejected at sample {index}')
            estimate = (state.x, state.y, state.z)
            norm = math.sqrt(sum(value*value for value in estimate))
            max_norm_error = max(max_norm_error, abs(norm - 1))
            dot = sum(a*b for a, b in zip(gravity, estimate)) / norm
            error = math.degrees(math.acos(max(-1., min(1., dot))))
            max_error = max(max_error, error)
            if error >= .03 or not math.isfinite(state.pitch) or not math.isfinite(state.roll):
                raise AssertionError(f'orientation mismatch at sample {index}: {error:.8f} degrees')
        result = {
            'schema': 'pocket-gravity-quaternion-oracle-v1', 'passed': True,
            'source_sha256': hashlib.sha256((directory / 'pocket_imu.c').read_bytes()).hexdigest(),
            'header_sha256': hashlib.sha256((directory / 'pocket_imu.h').read_bytes()).hexdigest(),
            'compiler': subprocess.check_output(command + ['--version'], text=True).splitlines()[0],
            'compiler_flags': flags, 'platform': platform.platform(), 'python': platform.python_version(),
            'reference': 'double-precision body-to-world quaternion propagation, compared with body gravity direction',
            'seed': SEED, 'steps': steps, 'rate_bound_dps': 250, 'dt_seconds': [.005, .04],
            'false_2g_samples': untrusted, 'error_limit_degrees': .03,
            'max_gravity_direction_error_degrees': max_error, 'max_unit_norm_error': max_norm_error,
            'scope': 'Host numerical synthetic check only. No board axes, sensor accuracy, USB or thermal qualification.',
        }
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=ROOT / 'firmware/main')
    parser.add_argument('--cc', default=os.environ.get('CC', 'cc'))
    parser.add_argument('--steps', type=int, default=20000)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if not 1 <= args.steps <= 1000000:
        parser.error('--steps must be from 1 to 1000000')
    result = verify(args.source, args.cc, args.steps)
    encoded = json.dumps(result, indent=2) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding='utf-8')
    print(encoded, end='')
