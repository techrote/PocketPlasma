"""Real-browser controller regressions with explicit synthetic CDC and storage fixtures.

The renderer is genuine Pyodide/xterm. USB objects below are test doubles: these
checks establish controller behavior, never physical enumeration, permissions,
axis orientation, LED wiring or thermal qualification.
"""
import argparse
import contextlib
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from browser_smoke import serve


FAKE_USB = r"""() => {
  window.__pocketFixture = {opens: 0, closes: 0, requests: 0, writes: 0, maxChannel: 0, badLengths: 0, signals: []};
  const fixture = window.__pocketFixture, serial = new EventTarget();
  serial.requestPort = () => {
    fixture.requests++;
    return new Promise(resolve => {
      fixture.select = () => resolve({
        open: async () => { fixture.opens++; },
        setSignals: async signals => { fixture.signals.push({...signals}); },
        close: async () => { fixture.closes++; },
        readable: new ReadableStream({start(controller) { fixture.input = controller; }}),
        writable: new WritableStream({write(packet) {
          fixture.writes++;
          if (packet.length !== 202) fixture.badLengths++;
          for (const channel of packet.slice(8, 200)) fixture.maxChannel = Math.max(fixture.maxChannel, channel);
        }}),
      });
    });
  };
  Object.defineProperty(navigator, 'serial', {value: serial, configurable: true});
}"""


def fixture_recording():
    neutral = {'roll': 0, 'pitch': 0, 'yawRate': 0, 'boot': False, 'touch': 0, 'shake': False}
    return {
        'schema': 'pocket-motion-v1', 'neutral': {'roll': 0, 'pitch': 0}, 'mapping': {},
        'frames': [{'ms': 0, 'sample': neutral}, {'ms': 10000, 'sample': {**neutral, 'roll': 35}}],
    }


def guarded_context(browser, url, external):
    origin = urlsplit(url)
    context = browser.new_context(
        viewport={'width': 1280, 'height': 800}, service_workers='block', accept_downloads=True,
    )

    def guard(route):
        requested = urlsplit(route.request.url)
        if ((requested.scheme, requested.netloc) == (origin.scheme, origin.netloc)
                or requested.scheme in ('data', 'blob')):
            route.continue_()
        else:
            external.append(route.request.url)
            route.abort()

    context.route('**/*', guard)
    return context


def wait_ready(page, url):
    page.goto(url, wait_until='domcontentloaded', timeout=90000)
    page.wait_for_function(
        'window.__pocketDiagnostics?.().plasmaReady && window.__plasmaMetrics?.presentedFrames >= 3',
        timeout=120000,
    )


def synthetic_device_cases(page):
    # A late chooser result must not reopen a source the user already left.
    page.locator('#pp-usb').click()
    page.wait_for_function('__pocketFixture.requests === 1')
    page.locator('#pp-sim').click()
    page.evaluate('__pocketFixture.select()')
    page.wait_for_timeout(100)
    assert page.evaluate('__pocketFixture.opens') == 0
    assert page.evaluate('__pocketDiagnostics().mode') == 'sim'

    page.locator('#pp-usb').click()
    page.evaluate('__pocketFixture.select()')
    page.wait_for_function('__pocketDiagnostics().connectionState === "connected"')
    page.evaluate(r"""() => {
      const fixture = window.__pocketFixture;
      const encode = value => new TextEncoder().encode(JSON.stringify(value) + '\n');
      fixture.input.enqueue(encode({v: 1, type: 'hello', device: 'PocketPlasma-S3', leds: 64}));
      fixture.sample = (seq, extra = {}) => fixture.input.enqueue(encode({
        v: 1, type: 'imu', seq, ms: seq * 33, roll: 35, pitch: 0, yawRate: 150,
        boot: false, touch: 0, shake: false, ...extra,
      }));
      fixture.sample(1); fixture.sample(2);
    }""")
    page.wait_for_function('__pocketDiagnostics().count === 2')
    assert page.evaluate('__pocketDiagnostics().motion.x') > 0
    page.wait_for_function('__pocketFixture.writes > 0')
    page.locator('#pp-recording > summary').click()
    # Renew the sample before opening the recorder so slow CI UI dispatch does
    # not accidentally test an already-stale connection.
    page.evaluate('__pocketFixture.sample(3)')
    page.locator('#pp-record').click()
    page.evaluate('__pocketFixture.sample(4)')
    page.wait_for_function('__pocketDiagnostics().recording.samples === 1')

    # No fresh telemetry: neutral controls, completed take, no more LED writes.
    page.wait_for_function('__pocketDiagnostics().stale', timeout=5000)
    assert page.evaluate('__pocketDiagnostics().motion.twist') == 0
    assert not page.evaluate('__pocketDiagnostics().recording.active')
    writes = page.evaluate('__pocketFixture.writes')
    page.wait_for_timeout(250)
    assert page.evaluate('__pocketFixture.writes') == writes

    # Dispatch the browser lifecycle events explicitly. This is an event-handling
    # fixture; it does not pretend to be a physical unplug or real device test.
    page.evaluate('__pocketFixture.sample(5)')
    page.wait_for_function('!__pocketDiagnostics().stale')
    page.evaluate('window.dispatchEvent(new Event("blur"))')
    assert page.evaluate('__pocketDiagnostics().suspended')
    page.evaluate('__pocketFixture.sample(6)')
    page.wait_for_timeout(100)
    assert page.evaluate('__pocketDiagnostics().motion.x') == 0
    writes = page.evaluate('__pocketFixture.writes')
    page.evaluate('window.dispatchEvent(new Event("focus"))')
    assert not page.evaluate('__pocketDiagnostics().suspended')
    assert page.evaluate('__pocketDiagnostics().stale')
    page.wait_for_timeout(120)
    assert page.evaluate('__pocketFixture.writes') == writes
    page.evaluate('__pocketFixture.sample(7)')
    page.wait_for_function('!__pocketDiagnostics().stale && __pocketDiagnostics().motion.x > 0')

    # Stream termination neutralises immediately, before the stale watchdog.
    page.evaluate('__pocketFixture.input.close()')
    page.wait_for_function('__pocketDiagnostics().connectionState === "disconnected"')
    assert page.evaluate('__pocketDiagnostics().motion.x') == 0
    page.locator('#pp-sim').click()
    page.wait_for_function('__pocketFixture.closes === 1')
    assert page.evaluate('__pocketFixture.maxChannel <= 46 && __pocketFixture.badLengths === 0')
    assert page.evaluate('__pocketFixture.signals[0]?.dataTerminalReady === true')
    assert page.evaluate('__pocketFixture.signals.every(signals => !Object.hasOwn(signals, "requestToSend"))')
    return page.evaluate('({opens: __pocketFixture.opens, closes: __pocketFixture.closes, requests: __pocketFixture.requests, writes: __pocketFixture.writes, maxChannel: __pocketFixture.maxChannel, signals: __pocketFixture.signals})')


def late_import_case(page):
    page.evaluate(r"""() => {
      const original = File.prototype.text;
      File.prototype.text = function() {
        if (this.name === 'delayed-fixture.json') {
          return new Promise(resolve => {
            window.__resolvePocketFile = () => original.call(this).then(resolve);
          });
        }
        return original.call(this);
      };
    }""")
    page.locator('#pp-file').set_input_files({
        'name': 'delayed-fixture.json', 'mimeType': 'application/json',
        'buffer': json.dumps(fixture_recording()).encode('utf-8'),
    })
    page.wait_for_function('typeof __resolvePocketFile === "function"')
    page.locator('#pp-sim').click()
    page.evaluate('__resolvePocketFile()')
    page.wait_for_function('document.querySelector("#pp-status").textContent.includes("import cancelled")')
    assert page.evaluate('__pocketDiagnostics().mode') == 'sim'
    assert page.evaluate('__pocketDiagnostics().replay') is None


def assert_pointer_reachable(page, selector):
    locator = page.locator(selector)
    locator.scroll_into_view_if_needed()
    assert locator.evaluate('''element => {
        const bounds = element.getBoundingClientRect();
        const hit = document.elementFromPoint(bounds.x + bounds.width / 2, bounds.y + bounds.height / 2);
        return hit === element || element.contains(hit);
    }'''), f'{selector} is covered by another control'
    locator.click()


def matrix_preview_cases(page):
    page.locator('#pp-matrix-setup > summary').click()
    page.locator('#pp-rotation').select_option('90')
    page.locator('#pp-serpentine').check()
    assert page.evaluate('__pocketDiagnostics().companion.layout.rotation') == 90
    page.locator('#pp-test-pattern').select_option('pixel')
    page.locator('#pp-test-index').fill('0')
    page.locator('#pp-test-start').click()
    page.wait_for_function('__pocketDiagnostics().ledSource === "test-pixel"')
    occupied = page.evaluate('''() => {
      const lit = id => {
        const data = document.getElementById(id).getContext('2d').getImageData(0, 0, 8, 8).data;
        return Array.from({length: 64}, (_, i) => i).filter(i => data[i * 4] || data[i * 4 + 1] || data[i * 4 + 2]);
      };
      return {logical: lit('pp-led'), wire: lit('pp-wire')};
    }''')
    assert occupied == {'logical': [0], 'wire': [7]}, occupied
    # Layout changes cancel the running test rather than leaving a misleading
    # smoothed pixel trail or silently extending the five-second bound.
    page.locator('#pp-mirror-x').check()
    assert not page.evaluate('__pocketDiagnostics().companion.testing')
    page.locator('#pp-test-start').click()
    page.wait_for_function('__pocketDiagnostics().companion.testing')
    page.wait_for_function('!__pocketDiagnostics().companion.testing', timeout=7500)
    page.wait_for_function('__pocketDiagnostics().ledSource !== "test-pixel"')
    page.locator('#pp-test-start').click()
    page.wait_for_function('__pocketDiagnostics().companion.testing')
    page.locator('#pp-sim').click()
    assert not page.evaluate('__pocketDiagnostics().companion.testing')
    return {'logical_pixel': occupied['logical'], 'rotated_wire_pixel': occupied['wire'], 'five_second_expiry': True, 'source_change_cancels': True}


def mobile_donor_cases(page, screenshot=None):
    page.set_viewport_size({'width': 390, 'height': 844})
    page.wait_for_function('''() => {
      const field = document.querySelector('#plasma-window').getBoundingClientRect();
      const studio = document.querySelector('#pocket-controller').getBoundingClientRect();
      return field.bottom < studio.top;
    }''')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    # Exercise the rightmost toolbar controls through actual pointer/keyboard
    # input. select_option alone would not prove that the toolbar can scroll.
    assert_pointer_reachable(page, '#fps-input')
    page.locator('#fps-input').fill('30')
    page.locator('#fps-input').press('Enter')
    page.wait_for_function('__plasmaMetrics.worker.fps === 30')
    assert_pointer_reachable(page, '#fps-preset')
    page.keyboard.press('Escape')
    assert_pointer_reachable(page, '#pt-input')
    page.locator('#pt-input').fill('18')
    page.locator('#pt-input').press('Enter')
    assert page.locator('#pt-input').input_value() == '18'
    assert_pointer_reachable(page, '#pt-preset')
    page.keyboard.press('Escape')
    assert_pointer_reachable(page, '#bg-input')
    page.locator('#bg-input').fill('040A10')
    page.locator('#bg-input').press('Enter')
    assert page.locator('#bg-input').input_value().upper() == '040A10'

    # Each donor panel must have an operable escape/minimise control when opened.
    for restore, dock, panel in [
        ('#restore-controls', '#dock-controls', '#controls-window'),
        ('#restore-energy', '#dock-energy', '#energy-panel'),
        ('#restore-lut', '#dock-lut', '#lut-window'),
    ]:
        if not page.locator(restore).is_visible():
            assert_pointer_reachable(page, dock)
        assert_pointer_reachable(page, restore)
        assert page.locator(panel).is_visible()
        assert_pointer_reachable(page, dock)
        assert page.locator(panel).is_hidden()
    if page.locator('#pp-collapse').get_attribute('aria-expanded') == 'false':
        page.locator('#pp-collapse').click()
    if screenshot:
        screenshot.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(screenshot))
    return page.evaluate('''() => ({
      viewport: {width: innerWidth, height: innerHeight},
      field: document.querySelector('#plasma-window').getBoundingClientRect().toJSON(),
      studio: document.querySelector('#pocket-controller').getBoundingClientRect().toJSON(),
      toolbar: {width: document.querySelector('.plasma-toolbar').clientWidth, scrollWidth: document.querySelector('.plasma-toolbar').scrollWidth},
    })''')


def diagnostics_export_case(page):
    page.locator('#pp-diagnostics > summary').click()
    page.wait_for_function('''() => {
      const measured = __pocketDiagnostics().performance;
      return measured?.browserWindow?.ready && measured.workerWindow.durationMs > 0;
    }''')
    before = page.evaluate('__plasmaMetrics.presentedFrames')
    with page.expect_download() as exported:
        page.locator('#pp-export-diagnostics').click()
    report = json.loads(Path(exported.value.path()).read_text(encoding='utf-8'))
    assert report['schema'] == 'pocket-diagnostics-v1'
    assert report['controller']['mode'] == 'sim'
    assert report['hardwareAcceptance'] == 'Not established by this host snapshot'
    measured = report['measurements']
    assert measured['browserWindow']['counts']['presentedFrames'] >= before
    assert measured['browserWindow']['durationMs'] >= 500
    assert measured['browserWindow']['rates']['presentedFrames'] >= 0
    worker = measured['workerWindow']
    assert worker['frames'] > 0 and worker['durationMs'] > 0
    assert abs(worker['producedFps'] - worker['frames'] * 1000 / worker['durationMs']) < 1e-9
    assert worker['averageComputeMs'] >= 0
    assert report['source']['available'] is True
    assert report['source']['integrationSha'] != report['source']['upstreamSha']
    assert measured['transport'] is None
    page.locator('#pp-restart-metrics').click()
    assert not page.evaluate('__pocketDiagnostics().performance.browserWindow.ready')
    return {
        'exported_schema': report['schema'], 'source': report['source'],
        'worker_window_ms': worker['durationMs'], 'worker_window_frames': worker['frames'],
        'browser_window_ms': measured['browserWindow']['durationMs'],
        'presented_frames': measured['browserWindow']['counts']['presentedFrames'],
        'measurement_restart': True,
    }


def denied_storage_case(page):
    assert page.locator('#pp-usb').is_disabled()
    assert page.locator('#pp-storage-note').get_attribute('hidden') is None
    page.locator('#pp-roll').fill('35')
    page.wait_for_function('__pocketDiagnostics().motion.x > .5')
    page.locator('#pp-presets > summary').click()
    page.locator('#pp-preset-name').fill('Session only')
    page.locator('#pp-save-new').click()
    assert page.evaluate('__pocketDiagnostics().presetCount') == 1
    assert 'session' in page.locator('#pp-status').text_content()
    return page.evaluate('__pocketDiagnostics()')


def run(url, browser_name='chromium', screenshot=None):
    external, errors = [], []
    with sync_playwright() as playwright:
        browser = getattr(playwright, browser_name).launch(headless=True)
        try:
            context = guarded_context(browser, url, external)
            context.add_init_script('(' + FAKE_USB + ')()')
            page = context.new_page()
            page.on('pageerror', lambda error: errors.append(str(error)))
            wait_ready(page, url)
            device = synthetic_device_cases(page)
            late_import_case(page)
            matrix = matrix_preview_cases(page)
            diagnostics = diagnostics_export_case(page)
            mobile = mobile_donor_cases(page, screenshot)
            context.close()
            context = guarded_context(browser, url, external)
            context.add_init_script('''
              Object.defineProperty(window, 'localStorage', {get() {throw new DOMException('Denied', 'SecurityError');}});
              Object.defineProperty(navigator, 'serial', {value: undefined});
            ''')
            page = context.new_page()
            page.on('pageerror', lambda error: errors.append(str(error)))
            wait_ready(page, url)
            denied_storage = denied_storage_case(page)
            assert not errors, errors
            assert not external, external
            return {
                'browser': browser_name + ' headless', 'browser_version': browser.version,
                'physical_hardware_tested': False, 'device_fixture': 'synthetic ReadableStream/WritableStream CDC',
                'synthetic_device': device, 'late_import_cancelled': True,
                'matrix_preview': matrix,
                'diagnostics_export': diagnostics,
                'mobile_donor_controls': mobile, 'denied_storage': denied_storage,
                'page_errors': errors, 'external_requests': external,
            }
        finally:
            browser.close()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    serving = cli.add_mutually_exclusive_group()
    serving.add_argument('--site', type=Path, help='Serve an offline staged site for this run')
    serving.add_argument('--url', default='http://127.0.0.1:8000/web/')
    cli.add_argument('--browser', choices=('chromium', 'firefox'), default='chromium')
    cli.add_argument('--output', type=Path)
    cli.add_argument('--screenshot', type=Path)
    args = cli.parse_args()
    with serve(args.site) if args.site else contextlib.nullcontext(args.url) as url:
        result = run(url, args.browser, args.screenshot)
    text = json.dumps(result, indent=2, sort_keys=True) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding='utf-8')
    print(text, end='')


if __name__ == '__main__':
    main()
