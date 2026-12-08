"""Exercise real browser -> WebSocket -> pyserial -> native parser with an emulated board.

Uses a POSIX pseudo-terminal, never a physical USB device. Requires Playwright,
pyserial, websockets and a C compiler. All renderer requests stay on loopback.
"""
import argparse
import asyncio
import contextlib
import ctypes
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.launch import create_server
from tools.serial_bridge import serve


class BoardFixture:
    def __init__(self, directory):
        import pty
        import tty
        self.master, self.keeper = pty.openpty()
        tty.setraw(self.keeper)
        self.port = os.ttyname(self.keeper)
        os.set_blocking(self.master, False)
        self.native_lock = threading.Lock()
        self.enabled = False
        self.running = True
        self.roll = 35
        self.sequence = 65000
        self.hello = True
        wrapper = Path(directory) / 'parser_host.c'
        wrapper.write_text('''#include "pocket_protocol.h"
#include "pocket_tx.h"
#include <string.h>
static pp_text_tx_t tx;
static pp_led_parser_t parser;
static uint8_t rgb[PP_RGB_BYTES];
static unsigned maximum=0;
void host_init(void){pp_parser_init(&parser);pp_text_tx_init(&tx);}
bool host_offer(const char *data,size_t size,bool priority){return pp_text_tx_offer(&tx,data,size,priority);}
size_t host_pending(uint8_t *out,size_t capacity){
    const uint8_t *data;size_t size=pp_text_tx_peek(&tx,&data);
    if(size>capacity)size=capacity;
    memcpy(out,data,size);return size;
}
void host_written(size_t size){(void)pp_text_tx_consume(&tx,size);}
void host_feed(const uint8_t *data,size_t size){
    for(size_t i=0;i<size;i++)if(pp_parser_byte(&parser,data[i],rgb))
        for(size_t c=0;c<PP_RGB_BYTES;c++)if(rgb[c]>maximum)maximum=rgb[c];
}
unsigned host_accepted(void){return parser.accepted;}
unsigned host_discarded(void){return parser.discarded;}
unsigned host_maximum(void){return maximum;}
''', encoding='utf-8')
        library = Path(directory) / 'parser.so'
        subprocess.run(['cc', '-std=c11', '-shared', '-fPIC', '-O2', '-Wall', '-Wextra', '-Werror',
                        '-I', str(ROOT/'firmware/main'), str(ROOT/'firmware/main/pocket_protocol.c'),
                        str(ROOT/'firmware/main/pocket_tx.c'), str(wrapper), '-o', str(library)], check=True)
        self.native = ctypes.CDLL(str(library))
        self.native.host_feed.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        self.native.host_offer.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_bool]
        self.native.host_pending.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        self.native.host_pending.restype = ctypes.c_size_t
        self.native.host_written.argtypes = [ctypes.c_size_t]
        self.native.host_init()
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def loop(self):
        next_sample = 0
        while self.running:
            now = time.monotonic()
            if self.enabled and now >= next_sample:
                next_sample = now + .033
                if self.hello:
                    self.offer(b'{"v":1,"type":"hello","device":"PocketPlasma-S3","leds":64}\n', True)
                    self.hello = False
                sample = dict(v=1, type='imu', seq=self.sequence, ms=int(now*1000)&0xffffffff,
                              roll=self.roll, pitch=-17, yawRate=60, boot=False, shake=False, touch=0)
                self.sequence = (self.sequence + 1) & 65535
                self.offer(json.dumps(sample, separators=(',', ':')).encode()+b'\n')
            pending = ctypes.create_string_buffer(256)
            with self.native_lock:
                size = self.native.host_pending(pending, len(pending))
            if size:
                try:
                    written = os.write(self.master, pending.raw[:size])
                except BlockingIOError:
                    written = 0
                with self.native_lock:
                    self.native.host_written(written)
            if select.select([self.master], [], [], .005)[0]:
                data = os.read(self.master, 4096)
                with self.native_lock:
                    self.native.host_feed(data, len(data))

    def offer(self, value, priority=False):
        with self.native_lock:
            self.native.host_offer(value, len(value), priority)

    def accepted(self):
        with self.native_lock:
            return self.native.host_accepted()

    def maximum(self):
        with self.native_lock:
            return self.native.host_maximum()

    def close(self):
        self.running = False
        self.thread.join(timeout=2)
        os.close(self.master)
        os.close(self.keeper)

    def stats(self):
        with self.native_lock:
            return {'accepted_led_frames':self.native.host_accepted(),
                    'discarded_led_frames':self.native.host_discarded(),
                    'maximum_host_led_channel':self.native.host_maximum()}


async def run(site, browser_name, output):
    if os.name != 'posix':
        raise RuntimeError('This fixture requires POSIX pseudo-terminals; it never substitutes a physical port')
    from playwright.async_api import async_playwright
    server = create_server(site, 0)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    web_port = server.server_port
    url = f'http://127.0.0.1:{web_port}/web/'
    errors, external, checks = [], [], []
    with tempfile.TemporaryDirectory(prefix='pocket-browser-board-') as directory:
        board = BoardFixture(directory)
        service = asyncio.create_task(serve(board.port, web_port=web_port))
        try:
            # Give the owned local bridge a chance to bind; startup errors remain
            # fatal and are observed before interacting with the UI.
            await asyncio.sleep(.05)
            if service.done(): await service
            async with async_playwright() as playwright:
                browser = await getattr(playwright, browser_name).launch(headless=True)
                context = await browser.new_context(viewport={'width':1440,'height':960}, service_workers='block')
                async def route(request):
                    parsed = urlsplit(request.request.url)
                    if (parsed.scheme in ('data','blob') or
                            parsed.hostname == '127.0.0.1' and parsed.port in (web_port,8765)):
                        await request.continue_()
                    else:
                        external.append(request.request.url)
                        await request.abort()
                await context.route('**/*', route)
                page = await context.new_page()
                page.on('pageerror', lambda error: errors.append(str(error)))
                await page.goto(url, wait_until='domcontentloaded')
                await page.wait_for_function('window.__pocketDiagnostics?.().plasmaReady && window.__plasmaMetrics?.presentedFrames>=3',timeout=120000)
                await page.locator('#pp-bridge').click()
                await page.wait_for_function("window.__pocketDiagnostics().connectionState==='connected'",timeout=10000)
                board.enabled = True
                await page.wait_for_function("window.__pocketDiagnostics().mode==='bridge' && window.__pocketDiagnostics().count>=10 && window.__pocketDiagnostics().motion.x>.5",timeout=15000)
                await page.wait_for_function("window.__pocketDiagnostics().ledSource==='live-xterm-background'",timeout=10000)
                async with asyncio.timeout(5):
                    while board.accepted()<5: await asyncio.sleep(.05)
                assert board.maximum() <= 46
                checks.append('actual browser telemetry changes the genuine renderer and sampled LED packets reach native C parser')
                if not await page.locator('#pp-recording').evaluate('(e)=>e.open'):
                    await page.locator('#pp-recording > summary').click()
                await page.locator('#pp-record').click()
                await page.wait_for_timeout(200)
                board.enabled = False
                await page.wait_for_function('window.__pocketDiagnostics().stale && window.__pocketDiagnostics().motion.x===0 && !window.__pocketDiagnostics().recording.active',timeout=5000)
                accepted = board.accepted()
                await page.wait_for_timeout(350)
                assert board.accepted() <= accepted+1
                checks.append('missing sensor data neutralizes motion, finalizes recording and inhibits outgoing LED packets')
                board.roll = -35
                board.sequence = 1
                board.hello = True
                board.enabled = True
                await page.wait_for_function('!window.__pocketDiagnostics().stale && window.__pocketDiagnostics().motion.x<-.5',timeout=10000)
                checks.append('device reboot Hello resynchronizes a restarted sequence and accepts fresh motion')
                await page.locator('#pp-sim').click()
                board.enabled = False
                await page.wait_for_function("window.__pocketDiagnostics().mode==='sim' && window.__pocketDiagnostics().motion.x===0",timeout=5000)
                accepted = board.accepted()
                await page.wait_for_timeout(250)
                assert board.accepted() <= accepted+1
                checks.append('explicit Simulator disconnect releases device source without retained tilt or queued output')
                assert not errors, errors
                assert not external, external
                result = {'result':'PASS','browser':browser_name,'browser_version':browser.version,
                          'scope':'synthetic board over POSIX serial; real browser/bridge/native parser; no physical hardware',
                          'source':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
                          'checks':checks,'board':board.stats(),'diagnostics':await page.evaluate('window.__pocketDiagnostics()'),
                          'page_errors':errors,'external_requests':external}
                if output:
                    output.parent.mkdir(parents=True,exist_ok=True)
                    output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
                print(json.dumps(result,indent=2))
                await browser.close()
        finally:
            service.cancel()
            with contextlib.suppress(asyncio.CancelledError): await service
            board.close()
            server.shutdown();server.server_close();server_thread.join(timeout=2)


if __name__ == '__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--site',type=Path,default=ROOT/'build/site')
    cli.add_argument('--browser',choices=['chromium','firefox'],default='chromium')
    cli.add_argument('--output',type=Path)
    args=cli.parse_args()
    asyncio.run(run(args.site,args.browser,args.output))
