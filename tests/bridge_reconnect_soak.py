"""Optional bounded reconnect campaign against one persistent production bridge.

Uses real localhost WebSockets, pinned pyserial/websockets and owned POSIX PTYs.
No browser, physical serial port, Windows COM port or USB device is involved.
Progress is flushed to JSONL; the summary remains explicitly incomplete until
the requested interval finishes. Requires pyserial 3.5 and websockets 15.0.1.

From a clean checkout with those dependencies available:
  python tests/bridge_reconnect_soak.py --seconds 900 --output build/bridge-soak.json
The bridge source can instead be selected with --source-root CLEAN_CHECKOUT.
This is an optional Linux campaign, not a regular CI job.
"""
import argparse
import asyncio
import concurrent.futures.thread
import contextlib
import datetime
import hashlib
import importlib.metadata
import importlib.util
import inspect
import io
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
MODES = ('normal', 'abrupt_tcp', 'invalid_packet', 'busy_client', 'missing_device',
         'pty_hangup', 'cancel_blocked_write')
HELLO = b'{"v":1,"type":"hello","device":"PocketPlasma-S3","leds":64}\n'


def checksum(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def identity(root):
    def git(*args):
        return subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()
    return {'commit': git('rev-parse', 'HEAD'), 'tree': git('rev-parse', 'HEAD^{tree}'),
            'dirty': bool(git('status', '--porcelain', '--untracked-files=normal')),
            'files': {name: checksum(root / name) for name in
                      ('tools/serial_bridge.py', 'tests/bridge_loopback.py')}}


class Tail(io.TextIOBase):
    def __init__(self):
        self.value = ''

    def write(self, text):
        self.value = (self.value + text)[-8192:]
        return len(text)


class Device:
    def __init__(self, alias):
        self.alias, self.master, self.keeper = alias, None, None
        self.replace()

    def replace(self):
        import pty
        import termios
        import tty
        self.close()
        self.master, self.keeper = pty.openpty()
        tty.setraw(self.keeper, termios.TCSANOW)
        os.set_blocking(self.keeper, False)
        self.alias.symlink_to(os.ttyname(self.keeper))

    def close(self):
        self.alias.unlink(missing_ok=True)
        for name in ('master', 'keeper'):
            descriptor = getattr(self, name)
            if descriptor is not None:
                os.close(descriptor)
                setattr(self, name, None)

    def drain(self):
        while select.select([self.master], [], [], 0)[0]:
            os.read(self.master, 65536)

    def pause_output(self):
        # Explicitly pause this owned PTY's kernel output. Filling its queue
        # until a large write returns EAGAIN is insufficient: the line
        # discipline can advance bytes and admit a later small LED packet.
        import termios
        termios.tcflow(self.keeper, termios.TCOOFF)
        try:
            os.write(self.keeper, b'\0' * 202)
        except BlockingIOError:
            return
        raise RuntimeError('owned PTY output-flow pause did not block the probe')

    def resume_output(self):
        import termios
        termios.tcflow(self.keeper, termios.TCOON)


def resources():
    status = Path('/proc/self/status').read_text()
    rss = next(int(line.split()[1]) * 1024 for line in status.splitlines() if line.startswith('VmRSS:'))
    return {'descriptors': len(list(Path('/proc/self/fd').iterdir())),
            'tasks': len(asyncio.all_tasks()), 'threads': threading.active_count(), 'rss_bytes': rss}


def executor_state(loop):
    """Observe CPython's real executor; do not replace or resize its pool."""
    executor = loop._default_executor
    if not isinstance(executor, concurrent.futures.ThreadPoolExecutor):
        raise RuntimeError('this campaign expects CPython\'s default ThreadPoolExecutor')
    frames = sys._current_frames()
    workers = []
    for thread in sorted(executor._threads, key=lambda item: item.name):
        if not thread.is_alive():
            continue
        frame = frames.get(thread.ident)
        idle = frame is not None and frame.f_code is concurrent.futures.thread._worker.__code__
        stack = []
        while frame is not None and len(stack) < 12:
            stack.append({'function': frame.f_code.co_name,
                          'file': Path(frame.f_code.co_filename).name, 'line': frame.f_lineno})
            frame = frame.f_back
        workers.append({'name': thread.name, 'ident': thread.ident, 'idle': idle,
                        'stack': [] if idle else stack})
    worker_ids = {row['ident'] for row in workers}
    return {'capacity': executor._max_workers, 'workers': workers,
            'other_threads': [{'name': thread.name, 'ident': thread.ident}
                              for thread in threading.enumerate() if thread.ident not in worker_ids]}


async def campaign(args, result, journal, save, real_stdout):
    import serial
    from websockets.asyncio.client import connect
    from websockets.exceptions import ConnectionClosed

    source = args.source_root.resolve()
    initial = identity(source)
    if initial['dirty']:
        raise ValueError('use a clean frozen source checkout for the campaign')
    result['source'] = initial
    fixture_path = source / 'tests' / 'bridge_loopback.py'
    spec = importlib.util.spec_from_file_location('pocket_owned_pty_fixture', fixture_path)
    fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)
    if Path(inspect.getsourcefile(fixture.serve)).resolve() != source / 'tools' / 'serial_bridge.py':
        raise ValueError('the imported bridge differs from the selected source checkout')
    counts = {mode: 0 for mode in MODES}
    result['cycles_by_mode'] = counts
    result['blocked_write_observations'] = 0
    loop, main_task = asyncio.get_running_loop(), asyncio.current_task()
    errors, stopped = [], asyncio.Event()
    loop.set_exception_handler(lambda _, context: errors.append(str(context.get('exception', context.get('message')))[:1000]))
    for signum in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(signum, stopped.set)
    started = time.monotonic()

    def event(data):
        journal.write(json.dumps({'elapsed_seconds': time.monotonic() - started, **data}) + '\n')
        journal.flush()

    async def closed(ws, expected):
        try:
            await asyncio.wait_for(ws.recv(), 2)
            raise AssertionError('connection did not close')
        except ConnectionClosed as error:
            if error.rcvd is None or error.rcvd.code != expected:
                raise AssertionError(f'expected close {expected}, observed {error}') from error

    def serial_write_active():
        # Observe the real pyserial worker without replacing its I/O methods.
        # This prevents a quick disconnect from passing without ever reaching
        # the deliberately blocked write under test.
        for frame in sys._current_frames().values():
            while frame is not None:
                if frame.f_code is serial.Serial.write.__code__:
                    return True
                frame = frame.f_back
        return False

    with tempfile.TemporaryDirectory(prefix='pocket reconnect owned ') as directory:
        device = Device(Path(directory) / 'selected-device')
        service = asyncio.create_task(fixture.serve(str(device.alias), web_port=8123), name='persistent-production-bridge')

        async def quiesce():
            deadline = time.monotonic() + 3
            while True:
                if service.done():
                    await service
                    raise AssertionError('persistent bridge stopped unexpectedly')
                pending = [task for task in asyncio.all_tasks()
                           if task not in (main_task, service) and not task.done()]
                state = executor_state(loop)
                result['executor_last'] = state
                busy = [row for row in state['workers'] if not row['idle']]
                if not pending and not busy:
                    return
                if time.monotonic() >= deadline:
                    raise AssertionError('session tasks or executor I/O survived cleanup: '
                                         + ', '.join(str(task.get_coro()) for task in pending)
                                         + '; workers=' + json.dumps(busy))
                await asyncio.sleep(.01)

        async def cycle(mode, number):
            device.drain()
            if mode == 'missing_device':
                device.alias.unlink()
                try:
                    async with connect('ws://127.0.0.1:8765', origin='http://localhost:8123', open_timeout=2) as ws:
                        await closed(ws, 1011)
                finally:
                    device.alias.symlink_to(os.ttyname(device.keeper))
                return
            async with connect('ws://127.0.0.1:8765', origin='http://127.0.0.1:8123', open_timeout=2) as ws:
                sequence = number & 65535
                os.write(device.master, HELLO + fixture.imu(sequence))
                hello = json.loads(await asyncio.wait_for(ws.recv(), 2))
                motion = json.loads(await asyncio.wait_for(ws.recv(), 2))
                assert hello['type'] == 'hello' and motion['type'] == 'imu' and motion['seq'] == sequence
                packet = fixture.led(sequence)
                await ws.send(packet)
                assert await asyncio.to_thread(fixture.read_exact, device.master, len(packet)) == packet
                if mode == 'busy_client':
                    async with connect('ws://127.0.0.1:8765', origin='http://localhost:8123', open_timeout=2) as second:
                        await closed(second, 1013)
                elif mode == 'invalid_packet':
                    await ws.send(b'bad packet')
                    await closed(ws, 1008)
                elif mode == 'pty_hangup':
                    os.close(device.master)
                    device.master = None
                    await closed(ws, 1011)
                elif mode in ('abrupt_tcp', 'cancel_blocked_write'):
                    if mode == 'cancel_blocked_write':
                        device.pause_output()
                    await ws.send(fixture.led((sequence + 1) & 65535))
                    if mode == 'cancel_blocked_write':
                        deadline = time.monotonic() + .2
                        while not serial_write_active():
                            if time.monotonic() >= deadline:
                                raise AssertionError('the real serial worker did not enter the blocked write')
                            await asyncio.sleep(.002)
                        result['blocked_write_observations'] += 1
                    else:
                        await asyncio.sleep(.02)
                    ws.transport.abort()
                    await ws.wait_closed()

        try:
            # Wait for this service to bind; never stop or reuse an unrelated
            # process already listening on the fixed production bridge port.
            for attempt in range(100):
                if service.done():
                    await service
                try:
                    async with connect('ws://127.0.0.1:8765', origin='http://localhost:8123', open_timeout=1):
                        pass
                    break
                except OSError:
                    if attempt == 99:
                        raise
                    await asyncio.sleep(.01)
            await quiesce()
            baseline = resources()
            result['baseline'] = baseline
            initial_executor = executor_state(loop)
            result['executor_capacity'] = initial_executor['capacity']
            result['executor_peak_workers'] = len(initial_executor['workers'])
            peaks = dict(baseline)
            minima = dict(baseline)
            number, last_save = 0, -30
            while not stopped.is_set() and time.monotonic() - started < args.seconds:
                cycle_start = time.monotonic()
                mode = MODES[number % len(MODES)]
                result['in_progress_cycle'] = {'number': number + 1, 'mode': mode}
                await asyncio.wait_for(cycle(mode, number), 12)
                await quiesce()
                if mode == 'pty_hangup':
                    device.replace()
                elif mode == 'cancel_blocked_write':
                    # Keep the OS write blocked until the production session
                    # has joined its worker and released the serial handle.
                    device.resume_output()
                observation = resources()
                state = executor_state(loop)
                result['executor_last'] = state
                result['executor_peak_workers'] = max(result['executor_peak_workers'], len(state['workers']))
                for key, value in observation.items():
                    peaks[key] = max(peaks[key], value)
                    minima[key] = min(minima[key], value)
                result.update(resources_last=observation, resources_min=minima, resources_max=peaks)
                if observation['descriptors'] != baseline['descriptors'] or observation['tasks'] != baseline['tasks']:
                    raise AssertionError('descriptors or live tasks grew after connection cleanup')
                if (state['capacity'] != initial_executor['capacity']
                        or len(state['workers']) > state['capacity']
                        or state['other_threads'] != initial_executor['other_threads']
                        or any(not row['idle'] for row in state['workers'])):
                    raise AssertionError('executor capacity changed, unowned threads grew, or session I/O survived')
                if errors:
                    raise AssertionError('unhandled event-loop exception: ' + errors[-1])
                counts[mode] += 1
                number += 1
                event({'cycle': number, 'mode': mode, 'cycle_seconds': time.monotonic() - cycle_start,
                       'resources_after_cleanup': observation,
                       'executor_idle_workers': sum(row['idle'] for row in state['workers']),
                       'executor_capacity': state['capacity']})
                result.update(cycles=number, elapsed_seconds=time.monotonic() - started,
                              resources_last=observation, resources_min=minima, resources_max=peaks,
                              event_loop_errors=errors)
                result.pop('in_progress_cycle', None)
                if time.monotonic() - started - last_save >= 30:
                    save()
                    print(json.dumps({'bridge_reconnect': 'running', 'cycles': number,
                                      'elapsed_seconds': result['elapsed_seconds'], 'resources': observation}), file=real_stdout, flush=True)
                    last_save = time.monotonic() - started
                remaining = max(0, 1 - (time.monotonic() - cycle_start))
                with contextlib.suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(stopped.wait(), remaining)
            if identity(source) != initial:
                raise AssertionError('the frozen source changed during the campaign')
            result['elapsed_seconds'] = time.monotonic() - started
            result['completed'] = not stopped.is_set() and result['elapsed_seconds'] >= args.seconds
            result['status'] = 'PASS' if result['completed'] and all(counts.values()) else 'INTERRUPTED'
        finally:
            service.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await service
            device.close()
            result['persistent_service_stopped'] = service.done()
            result['resources_after_service_cleanup'] = resources()
            result['elapsed_seconds'] = time.monotonic() - started
            event({'event': 'service_cleanup', 'completed': result.get('completed', False)})


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--source-root', type=Path, default=ROOT)
    cli.add_argument('--seconds', type=int, default=900)
    cli.add_argument('--output', type=Path, required=True)
    args = cli.parse_args()
    if sys.platform != 'linux' or not 7 <= args.seconds <= 1200:
        cli.error('use Linux owned PTYs and a bounded 7–1200 second interval')
    versions = {name: importlib.metadata.version(name) for name in ('pyserial', 'websockets')}
    if versions != {'pyserial': '3.5', 'websockets': '15.0.1'}:
        cli.error('use the pinned pyserial 3.5 and websockets 15.0.1 dependencies')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.output.exists():
        cli.error('choose a new report path; existing evidence is retained')
    result = {'schema': 'pocketplasma-bridge-reconnect-v1', 'status': 'RUNNING', 'completed': False,
              'requested_seconds': args.seconds, 'dependencies': versions,
              'started_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
              'python': sys.version, 'platform': sys.platform, 'pid': os.getpid(),
              'harness_sha256': checksum(__file__), 'physical_hardware_tested': False,
              'backpressure_fixture': 'Owned PTY TCOOFF, directly observed real pyserial write, TCOON only after session cleanup',
              'thread_scope': 'Actual default executor capacity; cached idle workers are retained, every session must release all I/O and create no unowned thread',
              'scope': 'One persistent production bridge; real localhost WebSockets and owned POSIX PTYs only'}
    tail, real_stdout = Tail(), sys.stdout

    def save():
        result['log_tail'] = tail.value
        temporary = args.output.with_suffix('.partial')
        temporary.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
        temporary.replace(args.output)

    with args.output.with_suffix('.jsonl').open('x', encoding='utf-8') as journal:
        save()
        try:
            with contextlib.redirect_stdout(tail), contextlib.redirect_stderr(tail):
                asyncio.run(campaign(args, result, journal, save, real_stdout))
            result['threads_after_executor_shutdown'] = [
                {'name': thread.name, 'ident': thread.ident} for thread in threading.enumerate()]
            if result['threads_after_executor_shutdown'] != result['executor_last']['other_threads']:
                raise AssertionError('executor workers survived asyncio.run shutdown')
        except (Exception, KeyboardInterrupt) as error:
            result.update(status='FAIL', completed=False, failure=f'{type(error).__name__}: {error}')
        finally:
            result['finished_utc'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
            save()
    print(json.dumps(result, indent=2))
    if result['status'] != 'PASS':
        raise SystemExit(1)


if __name__ == '__main__':
    main()
