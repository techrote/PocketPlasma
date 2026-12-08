"""Real localhost WebSocket <-> pyserial <-> POSIX pseudo-terminal qualification.

No physical device is used. This exercises the optional bridge with its actual
I/O libraries and OS streams; it does not establish USB enumeration or chooser
support. Requires pyserial 3.5 and websockets 15.0.1.
"""
import argparse
import asyncio
import contextlib
import importlib.metadata
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.serial_bridge import crc16, serve


def imu(sequence, **changes):
    data = dict(v=1, type='imu', seq=sequence, ms=sequence, pitch=12.5, roll=-23,
                yawRate=80, touch=0, shake=False, boot=False)
    data.update(changes)
    return json.dumps(data, separators=(',', ':')).encode() + b'\n'


def led(sequence):
    data = bytes((0xa5, 0x5a, 1, 0x4c, sequence & 255, sequence >> 8, 192, 0)) + bytes(range(192))
    return data + crc16(data[2:]).to_bytes(2, 'little')


def read_exact(handle, length, timeout=2):
    until = time.monotonic() + timeout
    data = bytearray()
    while len(data) < length:
        remaining = until - time.monotonic()
        if remaining <= 0 or not select.select([handle], [], [], remaining)[0]:
            raise TimeoutError(f'pseudo-device received {len(data)}/{length} bytes')
        data.extend(os.read(handle, length - len(data)))
    return bytes(data)


async def run():
    if os.name != 'posix':
        raise RuntimeError('This OS fixture requires POSIX pseudo-terminals; no physical port is substituted')
    import pty
    import termios
    import tty
    from websockets.asyncio.client import connect
    from websockets.exceptions import InvalidStatus, ConnectionClosed

    master, keeper = pty.openpty()
    tty.setraw(keeper, termios.TCSANOW)
    port = os.ttyname(keeper)
    # An owned symlink also lets the test simulate a missing selected device
    # without ever attempting to open an unrelated serial port.
    aliases = tempfile.TemporaryDirectory(prefix='pocket-bridge-')
    selected = Path(aliases.name) / 'selected-device'
    selected.symlink_to(port)
    service = asyncio.create_task(serve(str(selected), web_port=8123))
    checks = []
    try:
        # The test process owns the server and browser-side sockets in the same
        # namespace. Readiness retries are bounded and never choose a real port.
        for attempt in range(100):
            try:
                ws = await connect('ws://127.0.0.1:8765', origin='http://127.0.0.1:8123', open_timeout=1)
                break
            except OSError:
                if service.done(): await service
                if attempt == 99: raise
                await asyncio.sleep(.01)
        async with ws:
            hello = b'{"v":1,"type":"hello","device":"PocketPlasma-S3","leds":64}\n'
            os.write(master, hello)
            assert json.loads(await asyncio.wait_for(ws.recv(), 2))['type'] == 'hello'
            # A malformed UTF-8 line, overlong line, missing fields, and a valid
            # record share the real serial stream. Only the valid record arrives.
            os.write(master, b'\xff\n' + b'x' * 600 + b'\n' + b'{"v":1,"type":"imu"}\n' + imu(65535))
            assert json.loads(await asyncio.wait_for(ws.recv(), 2))['seq'] == 65535
            os.write(master, imu(0) + imu(0) + imu(1))
            # Coalescing may skip seq0; the newest seq1 must arrive promptly.
            seen = []
            while 1 not in seen:
                seen.append(json.loads(await asyncio.wait_for(ws.recv(), 2))['seq'])
            assert len(seen) == len(set(seen))
            checks.append('real serial typed telemetry, fragmentation recovery, sequence wrap')
            packet = led(65535)
            await ws.send(packet)
            assert await asyncio.to_thread(read_exact, master, len(packet)) == packet
            packet = led(0)
            await ws.send(packet)
            assert await asyncio.to_thread(read_exact, master, len(packet)) == packet
            checks.append('byte-exact CRC LED packets over real pyserial')
            # Another browser cannot acquire the same device session.
            async with connect('ws://127.0.0.1:8765', origin='http://localhost:8123') as second:
                try:
                    await asyncio.wait_for(second.recv(), 2)
                    raise AssertionError('second bridge client was not rejected')
                except ConnectionClosed as error:
                    assert error.rcvd.code == 1013
            checks.append('exclusive device ownership')
            for origin in (None, 'http://example.invalid:8123', 'http://127.0.0.1:8000'):
                try:
                    async with connect('ws://127.0.0.1:8765', origin=origin, open_timeout=2):
                        raise AssertionError('foreign/missing Origin was accepted')
                except InvalidStatus as error:
                    assert error.response.status_code == 403
            checks.append('exact loopback Origin restriction and alternate web port')
            await ws.send(b'invalid LED frame')
            try:
                await asyncio.wait_for(ws.recv(), 2)
                raise AssertionError('invalid LED frame was not rejected')
            except ConnectionClosed as error:
                assert error.rcvd.code == 1008
            checks.append('invalid binary input closes with policy status')
        # Wait only for bounded I/O cancellation, then use a fresh session.
        for attempt in range(100):
            async with connect('ws://127.0.0.1:8765', origin='http://localhost:8123') as reconnected:
                os.write(master, hello + imu(1))
                try:
                    value = json.loads(await asyncio.wait_for(reconnected.recv(), 2))
                    assert value['type'] == 'hello'
                    break
                except ConnectionClosed as error:
                    if error.rcvd.code != 1013 or attempt == 99: raise
            await asyncio.sleep(.01)
        checks.append('clean disconnect and new client re-acquisition')
        selected.unlink()
        for cycle in range(2):
            for attempt in range(100):
                async with connect('ws://127.0.0.1:8765', origin='http://localhost:8123') as missing:
                    try:
                        await asyncio.wait_for(missing.recv(), 2)
                        raise AssertionError('unavailable CDC port did not close the browser session')
                    except ConnectionClosed as error:
                        if error.rcvd.code == 1011:
                            assert 'CDC port unavailable' in error.rcvd.reason
                            break
                        if error.rcvd.code != 1013 or attempt == 99: raise
                await asyncio.sleep(.01)
        checks.append('unavailable CDC port reports an actionable close and releases ownership')
        return {
            'scope': 'POSIX pseudo-terminal and actual localhost WebSocket; no hardware',
            'source': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
            'pyserial': importlib.metadata.version('pyserial'),
            'websockets': importlib.metadata.version('websockets'),
            'checks': checks,
            'result': 'PASS',
        }
    finally:
        service.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await service
        os.close(master)
        os.close(keeper)
        aliases.cleanup()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--output', type=Path)
    args = cli.parse_args()
    result = asyncio.run(run())
    text = json.dumps(result, indent=2) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding='utf-8')
    print(text, end='')


if __name__ == '__main__':
    main()
