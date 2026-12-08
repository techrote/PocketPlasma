#!/usr/bin/env python3
"""Opt-in loopback bridge for runtimes whose WebSerial chooser is unavailable.

Install: pip install pyserial==3.5 websockets==15.0.1
Run: python tools/serial_bridge.py --port COM5 [--web-port 8000]
Only typed PocketPlasma telemetry and LED packets are relayed. No port is chosen
or opened automatically; this is not a generic serial command service.
"""
import argparse
import asyncio
import contextlib
import contextvars
import json
import math
import sys

FRAME_SIZE = 202
MAX_LINE_BYTES = 512
ORIGINS = ('http://localhost:8000', 'http://127.0.0.1:8000')


def crc16(data):
    crc = 0xffff
    for value in data:
        crc ^= value << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xffff if crc & 0x8000 else (crc << 1) & 0xffff
    return crc


def valid_led_frame(frame):
    return (isinstance(frame, bytes) and len(frame) == FRAME_SIZE
            and frame[:4] == bytes((0xa5, 0x5a, 1, 0x4c))
            and frame[6:8] == bytes((192, 0))
            and frame[-2:] == crc16(frame[2:-2]).to_bytes(2, 'little'))


def newer_sequence(seq, previous):
    return previous is None or 0 < ((seq - previous) & 65535) < 32768


def integer(value, low, high):
    return (type(value) in (int, float) and low <= value <= high
            and math.isfinite(value) and int(value) == value)


def validate_telemetry(value):
    """Canonical schema shared with the browser; never forward arbitrary JSON."""
    if not isinstance(value, dict) or not integer(value.get('v'), 1, 1):
        return None
    if value.get('type') == 'hello':
        if value.get('device') == 'PocketPlasma-S3' and integer(value.get('leds'), 64, 64):
            return {'v': 1, 'type': 'hello', 'device': 'PocketPlasma-S3', 'leds': 64}
        return None
    if value.get('type') != 'imu':
        return None
    for key, maximum in (('seq', 65535), ('ms', 0xffffffff), ('touch', 3)):
        if not integer(value.get(key), 0, maximum):
            return None
    if type(value.get('boot')) is not bool or type(value.get('shake')) is not bool:
        return None
    for key, limit in (('pitch', 180), ('roll', 180), ('yawRate', 4000)):
        number = value.get(key)
        if type(number) not in (float, int) or abs(number) > limit or not math.isfinite(number):
            return None
    canonical = {key: value[key] for key in
                 ('v', 'type', 'seq', 'ms', 'pitch', 'roll', 'yawRate', 'shake', 'touch', 'boot')}
    for key in ('v', 'seq', 'ms', 'touch'):
        canonical[key] = int(canonical[key])
    return canonical


def reject_constant(_):
    raise ValueError('non-JSON numeric constant')


class TelemetryDecoder:
    """Bounded byte-line decoder; a discarded line stays discarded to newline."""
    def __init__(self):
        self.pending = bytearray()
        self.discard = False
        self.sequence = None
        self.invalid = 0
        self.stale = 0

    def feed(self, chunk):
        if len(chunk) > 8192:
            self.pending.clear()
            self.discard = chunk[-1] != 10
            self.invalid += 1
            return []
        output = []
        for value in chunk:
            if value != 10:
                if not self.discard:
                    if len(self.pending) == MAX_LINE_BYTES:
                        self.pending.clear()
                        self.discard = True
                        self.invalid += 1
                    else:
                        self.pending.append(value)
                continue
            if self.discard:
                self.discard = False
                self.pending.clear()
                continue
            try:
                decoded = json.loads(self.pending.decode('utf-8'), parse_constant=reject_constant)
                frame = validate_telemetry(decoded)
            except (UnicodeDecodeError, ValueError, OverflowError):
                frame = None
            self.pending.clear()
            if frame is None:
                self.invalid += 1
                continue
            if frame['type'] == 'hello':
                self.sequence = None
            elif not newer_sequence(frame['seq'], self.sequence):
                self.stale += 1
                continue
            else:
                self.sequence = int(frame['seq'])
            output.append(frame)
        return output


class LatestSlot:
    """One unsent item; slow I/O cannot accumulate historical output."""
    def __init__(self):
        self.value = None
        self.ready = asyncio.Event()
        self.replaced = 0

    def put(self, value):
        if self.value is not None:
            self.replaced += 1
        self.value = value
        self.ready.set()

    async def take(self):
        await self.ready.wait()
        value = self.value
        self.value = None
        self.ready.clear()
        return value


class TelemetrySlot:
    """Preserve a reboot Hello before the newest unsent IMU sample."""
    def __init__(self):
        self.hello = None
        self.imu = None
        self.ready = asyncio.Event()
        self.replaced = 0

    def put(self, frame):
        if frame['type'] == 'hello':
            self.replaced += int(self.hello is not None) + int(self.imu is not None)
            self.hello = frame
            self.imu = None
        else:
            self.replaced += int(self.imu is not None)
            self.imu = frame
        self.ready.set()

    async def take(self):
        await self.ready.wait()
        if self.hello is not None:
            value, self.hello = self.hello, None
        else:
            value, self.imu = self.imu, None
        if self.hello is None and self.imu is None:
            self.ready.clear()
        return value


async def _join_owned(operation, cancelled=None):
    """Join an owned future before propagating any caller cancellation."""
    while not operation.done():
        try:
            await asyncio.shield(operation)
        except asyncio.CancelledError as error:
            if cancelled is None:
                cancelled = error
        except Exception:
            break
    if cancelled is not None:
        # Consume a late I/O failure too; cancellation keeps its original cause
        # and count, and no exception is left in a detached future.
        with contextlib.suppress(Exception, asyncio.CancelledError):
            operation.result()
        raise cancelled
    return operation.result()


async def serial_call(method, *args):
    """Join a bounded pyserial operation before its session closes the handle."""
    # A to_thread Task itself can be cancelled by asyncio.run's all-task
    # shutdown. This private executor Future stays shielded until the actual
    # operation finishes; copy_context retains to_thread's context semantics.
    operation = asyncio.get_running_loop().run_in_executor(
        None, contextvars.copy_context().run, method, *args)
    return await _join_owned(operation)


async def session(ws, port, stats=None):
    stats = stats if stats is not None else {}
    stats.update(telemetry_sent=0, led_sent=0, led_stale=0)
    decoder = TelemetryDecoder()
    telemetry, led = TelemetrySlot(), LatestSlot()

    async def read_device():
        while True:
            chunk = await serial_call(port.read, 128)
            if not chunk:
                await asyncio.sleep(.005)
                continue
            for frame in decoder.feed(chunk):
                telemetry.put(frame)

    async def send_telemetry():
        while True:
            frame = await telemetry.take()
            await ws.send(json.dumps(frame, separators=(',', ':'), allow_nan=False).encode('utf-8') + b'\n')
            stats['telemetry_sent'] += 1

    async def receive_led():
        previous = None
        async for frame in ws:
            if not valid_led_frame(frame):
                await ws.close(code=1008, reason='invalid LED packet')
                return
            sequence = int.from_bytes(frame[4:6], 'little')
            if not newer_sequence(sequence, previous):
                stats['led_stale'] += 1
                continue
            previous = sequence
            led.put(frame)

    async def write_device():
        while True:
            frame = await led.take()
            sent = await serial_call(port.write, frame)
            if sent != len(frame):
                raise OSError('short serial write')
            stats['led_sent'] += 1

    tasks = [asyncio.create_task(task()) for task in
             (read_device, send_telemetry, receive_led, write_device)]
    cancelled = None
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            error = task.exception()
            if error:
                raise error
    except asyncio.CancelledError as error:
        cancelled = error
        raise
    finally:
        for task in tasks:
            task.cancel()
        for method in ('cancel_read', 'cancel_write'):
            with contextlib.suppress(Exception):
                getattr(port, method, lambda: None)()
        try:
            await _join_owned(asyncio.gather(*tasks, return_exceptions=True), cancelled)
        finally:
            stats.update(telemetry_invalid=decoder.invalid, telemetry_stale=decoder.stale,
                         telemetry_replaced=telemetry.replaced, led_replaced=led.replaced)
    return stats


def web_origins(web_port):
    if type(web_port) is not int or not 1 <= web_port <= 65535:
        raise ValueError('web port must be between 1 and 65535')
    suffix = '' if web_port == 80 else ':' + str(web_port)
    return ('http://localhost' + suffix, 'http://127.0.0.1' + suffix)


async def serve(device_port, web_port=8000):
    try:
        import serial
        from websockets.asyncio.server import serve as websocket_server
        from websockets.exceptions import ConnectionClosed
    except ImportError as error:
        raise RuntimeError('Install pyserial and websockets as listed in docs/QUICKSTART.md') from error
    origins = web_origins(web_port)
    occupied = asyncio.Lock()

    async def handle(ws):
        if occupied.locked():
            await ws.close(code=1013, reason='device busy')
            return
        async with occupied:
            # Finite timeouts are part of the shutdown contract, not optional
            # performance tuning. Never close a port under a detached I/O task.
            try:
                with serial.Serial(device_port, baudrate=115200, timeout=.05, write_timeout=.3) as port:
                    await session(ws, port)
            except ConnectionClosed:
                pass  # A browser leaving is an ordinary session boundary.
            except OSError as error:
                print(f'PocketPlasma CDC unavailable: {error}', file=sys.stderr, flush=True)
                await ws.close(code=1011, reason='CDC port unavailable; check the port and close other serial applications')

    async with websocket_server(handle, '127.0.0.1', 8765, origins=origins,
                                max_size=FRAME_SIZE, max_queue=2, write_limit=2048,
                                compression=None, ping_interval=10, close_timeout=2):
        print(f'PocketPlasma: {device_port} -> ws://127.0.0.1:8765', flush=True)
        print('Allowed browser origins: ' + ', '.join(origins), flush=True)
        await asyncio.Future()


def print_available_ports():
    """List OS port descriptions on request, without opening or choosing one."""
    try:
        from serial.tools.list_ports import comports
    except ImportError as error:
        raise RuntimeError('Install pyserial as listed in docs/QUICKSTART.md') from error
    ports = sorted(comports(), key=lambda port: port.device)
    if not ports:
        print('No serial ports reported by the operating system.')
        return
    # USB descriptors are external text, not terminal control sequences.
    def clean(value):
        return ''.join(char if char.isprintable() else ' ' for char in str(value))[:160]
    for port in ports:
        identity = f'{port.vid:04X}:{port.pid:04X}' if port.vid is not None and port.pid is not None else 'no USB ID'
        print(f'{clean(port.device)}  {identity}  {clean(port.description)}')
    print('No device was opened. Use --port with the intended PocketPlasma CDC port.')


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    operation = cli.add_mutually_exclusive_group(required=True)
    operation.add_argument('--port', help='Explicit CDC port, e.g. COM5 or /dev/ttyACM0')
    operation.add_argument('--list-ports', action='store_true', help='List OS port descriptions without opening a device')
    cli.add_argument('--web-port', type=int, default=8000, help='Port used by tools/launch.py (default 8000)')
    opts = cli.parse_args(argv)
    try:
        web_origins(opts.web_port)
    except ValueError as error:
        cli.error(str(error))
    try:
        if opts.list_ports:
            print_available_ports()
        else:
            asyncio.run(serve(opts.port, opts.web_port))
    except KeyboardInterrupt:
        pass
    except (OSError, RuntimeError) as error:
        cli.exit(1, f'PocketPlasma bridge: {error}\n')


if __name__ == '__main__':
    main()
