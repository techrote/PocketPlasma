"""Compare the staged renderer on one host; this is not a browser/CEF benchmark.

Example: python tests/benchmark_renderer.py --revision f2bf69c --output build/renderer-before.json
The exact same palette, motion, clock and dimensions are used for every revision.
"""
import argparse
import hashlib
import json
import math
import platform
import statistics
import subprocess
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_renderer(revision=None):
    def source(path):
        if revision:
            return subprocess.check_output(
                ['git', 'show', f'{revision}:{path}'], cwd=ROOT, text=True)
        return (ROOT / path).read_text(encoding='utf-8')

    upstream = source('vendor/plasmaterm/plasma.py')
    hook = source('web/pocket/python-hook.py')
    module = types.ModuleType('pocket_renderer_benchmark')
    module.__file__ = str(ROOT / 'vendor/plasmaterm/plasma.py')
    exec(compile(upstream + '\n' + hook, module.__file__, 'exec'), module.__dict__)
    module.RUNNING_IN_BROWSER = True
    module._benchmark_identity = {
        'upstream_sha256': hashlib.sha256(upstream.encode()).hexdigest(),
        'hook_sha256': hashlib.sha256(hook.encode()).hexdigest(),
    }
    return module


def benchmark(revision=None, frames=30, dimensions=((80, 30), (120, 40), (160, 50))):
    module = load_renderer(revision)
    palette = [f'\x1b[48;2;{i};{(i * 17) % 256};{255 - i}m' for i in range(256)]
    results = []
    for cols, rows in dimensions:
        module.set_browser_terminal_size(cols, rows)
        for mode in range(12):
            runtime = types.SimpleNamespace(
                pocket_target=(mode, 1., 1.), pocket_mode=mode,
                pocket_previous_mode=mode, pocket_blend=1., pocket_scale=1.,
                pocket_motion=(.3, -.4, .1, .5), pocket_phase=0., pocket_clock=0.)
            module._pocket_context = runtime
            durations, byte_sizes = [], []
            for index in range(frames + 5):
                clock = (index + 1) / 30
                started = time.perf_counter_ns()
                frame = module.render(clock * 1.2, palette, .6, .35, .45, .6, clock, False)
                elapsed = (time.perf_counter_ns() - started) / 1e6
                if index >= 5:
                    durations.append(elapsed)
                    byte_sizes.append(len(frame.encode()))
            results.append({
                'columns': cols, 'rows': rows, 'mode': mode,
                'median_ms': round(statistics.median(durations), 4),
                'p95_ms': round(sorted(durations)[int(.95 * (len(durations) - 1))], 4),
                'median_ansi_bytes': statistics.median(byte_sizes),
                'last_frame_sha256': hashlib.sha256(frame.encode()).hexdigest(),
            })
    return {
        'schema': 'pocket-renderer-benchmark-v1',
        'source': revision or 'working-tree', 'python': platform.python_version(),
        'platform': platform.platform(), 'frames_per_case': frames,
        'scope': 'Native CPython staged render() only; no Pyodide, xterm, CEF or hardware claims.',
        'results': results,
    }


def compare(revision, frames=40, moving=False, dimensions=((80, 30), (120, 40), (160, 50))):
    """Interleave versions, and record thread CPU time separately from VM scheduling."""
    modules = (load_renderer(revision), load_renderer())
    palette = [f'\x1b[48;2;{i};{(i * 17) % 256};{255 - i}m' for i in range(256)]
    results = []
    for cols, rows in dimensions:
        for module in modules:
            module.set_browser_terminal_size(cols, rows)
        for mode in range(12):
            runtimes = [types.SimpleNamespace(
                pocket_target=(mode, 1., 1.), pocket_mode=mode,
                pocket_previous_mode=mode, pocket_blend=1., pocket_scale=1.,
                pocket_motion=(.3, -.4, .1, .5), pocket_phase=0., pocket_clock=0.) for _ in modules]
            wall, cpu, last = [[], []], [[], []], ['', '']
            identical = True
            for index in range(frames + 5):
                clock = (index + 1) / 30
                # Alternate which implementation runs first, to reduce time/order bias.
                for version in (0, 1) if index % 2 else (1, 0):
                    module, runtime = modules[version], runtimes[version]
                    if moving:
                        runtime.pocket_motion = (.3 * math.sin(clock), -.4 * math.cos(clock), .1 * math.sin(clock * 2), .5)
                    module._pocket_context = runtime
                    wall_start, cpu_start = time.perf_counter_ns(), time.thread_time_ns()
                    last[version] = module.render(clock * 1.2, palette, .6, .35, .45, .6, clock, False)
                    cpu_elapsed = (time.thread_time_ns() - cpu_start) / 1e6
                    wall_elapsed = (time.perf_counter_ns() - wall_start) / 1e6
                    if index >= 5:
                        wall[version].append(wall_elapsed)
                        cpu[version].append(cpu_elapsed)
                identical = identical and last[0] == last[1]
            def summary(version):
                return {
                    'median_ms': round(statistics.median(wall[version]), 4),
                    'p95_ms': round(sorted(wall[version])[int(.95 * (frames - 1))], 4),
                    'median_cpu_ms': round(statistics.median(cpu[version]), 4),
                    'p95_cpu_ms': round(sorted(cpu[version])[int(.95 * (frames - 1))], 4),
                    'last_frame_sha256': hashlib.sha256(last[version].encode()).hexdigest(),
                }
            before, after = summary(0), summary(1)
            results.append({
                'columns': cols, 'rows': rows, 'mode': mode, 'identical_ansi': identical,
                'before': before, 'after': after,
                'wall_speedup': round(before['median_ms'] / after['median_ms'], 3),
                'cpu_speedup': round(before['median_cpu_ms'] / after['median_cpu_ms'], 3),
            })
    return {
        'schema': 'pocket-renderer-comparison-v1', 'before_ref': revision,
        'source_hashes': [module._benchmark_identity for module in modules],
        'python': platform.python_version(), 'platform': platform.platform(),
        'frames_per_case': frames, 'motion': 'moving' if moving else 'static',
        'scope': 'Interleaved native CPython render() only; no Pyodide, xterm, CEF or hardware claims.',
        'all_ansi_identical': all(result['identical_ansi'] for result in results), 'results': results,
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--revision')
    source.add_argument('--compare', metavar='BASE_REF')
    parser.add_argument('--moving', action='store_true', help='Change the pose every frame in the interleaved comparison')
    parser.add_argument('--frames', type=int, default=30)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.frames < 3:
        parser.error('--frames must be at least 3')
    result = compare(args.compare, args.frames, args.moving) if args.compare else benchmark(args.revision, args.frames)
    encoded = json.dumps(result, indent=2) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding='utf-8')
    else:
        print(encoded, end='')
