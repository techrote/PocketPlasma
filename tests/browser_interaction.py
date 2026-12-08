"""Real-browser controller regressions with explicit synthetic CDC and storage fixtures.

The renderer is genuine Pyodide/xterm. USB objects below are test doubles: these
checks establish controller behavior, never physical enumeration, permissions,
axis orientation, LED wiring or thermal qualification.
"""
import argparse
import contextlib
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from playwright.sync_api import sync_playwright
from browser_smoke import serve


FAKE_USB = r"""() => {
  window.__pocketFixture = {opens: 0, closes: 0, requests: 0, writes: 0, maxChannel: 0, badLengths: 0, signals: []};
  const fixture = window.__pocketFixture, serial = new EventTarget();
  serial.requestPort = () => {
    fixture.requests++;
    return new Promise((resolve, reject) => {
      fixture.reject = reject;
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


def failure_observation(page):
    """A crashed/unresponsive page must not swallow the original failure log."""
    try:
        return page.wait_for_function('''() => ({
          last_state: window.__pocketDiagnostics?.() ?? null,
          recent_synthetic_samples: window.__pocketFixture?.lastSamples ?? [],
        })''', timeout=2000).json_value()
    except Exception as error:
        return {'state_unavailable': str(error)[:500]}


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
      fixture.sample = (seq, extra = {}) => {
        const sample = {v: 1, type: 'imu', seq, ms: seq * 33, roll: 35, pitch: 0, yawRate: 150,
          boot: false, touch: 0, shake: false, ...extra};
        fixture.lastSamples ??= [];
        fixture.lastSamples.push({seq, at: performance.now(), roll: sample.roll, boot: sample.boot, touch: sample.touch, shake: sample.shake});
        if (fixture.lastSamples.length > 8) fixture.lastSamples.shift();
        fixture.input.enqueue(encode(sample));
      };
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

    # An empty take interrupted by stale hardware must keep the previous
    # non-empty take available for export.
    page.evaluate('__pocketFixture.sample(8)')
    page.locator('#pp-record').click()
    page.wait_for_function('!__pocketDiagnostics().recording.active && __pocketDiagnostics().stale', timeout=5000)
    assert page.locator('#pp-export').is_enabled()
    with page.expect_download() as retained:
        page.locator('#pp-export').click()
    take = json.loads(Path(retained.value.path()).read_text(encoding='utf-8'))
    assert len(take['frames']) == 1
    assert take['initialState']['schema'] == 'pocket-mapper-state-v1'

    # Re-centre resets tilt response, not the physical button latches. Keep a
    # synthetic BOOT/touch/shake hold fresh beyond the shake cooldown, then use
    # the real UI button and verify that no composition or LUT edge repeats.
    page.evaluate('''() => {
      const fixture = __pocketFixture;
      fixture.nextSeq = 9; fixture.heldCount = 0;
      const hold = () => {
        fixture.sample(fixture.nextSeq++, {boot: true, touch: 1, shake: true});
        fixture.heldCount++;
      };
      hold(); fixture.holdTimer = setInterval(hold, 100);
    }''')
    page.wait_for_function('__pocketFixture.heldCount >= 23')
    held_before = page.evaluate('({composition: __pocketDiagnostics().composition, lut: __plasmaMetrics.worker.activeLut, held: __pocketFixture.heldCount})')
    page.locator('#pp-center').click()
    page.wait_for_function('count => __pocketFixture.heldCount >= count', arg=held_before['held'] + 12)
    held_after = page.evaluate('({composition: __pocketDiagnostics().composition, lut: __plasmaMetrics.worker.activeLut})')
    assert held_after == {key: held_before[key] for key in ('composition', 'lut')}
    page.evaluate('''() => {
      const fixture = __pocketFixture;
      clearInterval(fixture.holdTimer);
      // USB can deliver a released sample immediately after a held sample.
      // A time-based smoother need not cross an arbitrary threshold in that
      // tiny interval; retain normal telemetry cadence until motion is seen.
      fixture.sample(fixture.nextSeq++, {boot: true, touch: 1, shake: true});
      fixture.releasedSamples = 0;
      const released = () => { fixture.sample(fixture.nextSeq++, {roll: -35}); fixture.releasedSamples++; };
      released(); fixture.releaseTimer = setInterval(released, 100);
    }''')
    page.wait_for_function('!__pocketDiagnostics().stale && __pocketDiagnostics().motion.x < -.1', timeout=5000)
    released_samples = page.evaluate('__pocketFixture.releasedSamples')

    # Stream termination neutralises immediately, before the stale watchdog.
    page.evaluate('clearInterval(__pocketFixture.releaseTimer); __pocketFixture.input.close()')
    page.wait_for_function('__pocketDiagnostics().connectionState === "disconnected"')
    assert page.evaluate('__pocketDiagnostics().motion.x') == 0
    page.locator('#pp-sim').click()
    page.wait_for_function('__pocketFixture.closes === 1')
    assert page.evaluate('__pocketFixture.maxChannel <= 46 && __pocketFixture.badLengths === 0')
    assert page.evaluate('__pocketFixture.signals[0]?.dataTerminalReady === true')
    assert page.evaluate('__pocketFixture.signals.every(signals => !Object.hasOwn(signals, "requestToSend"))')
    page.wait_for_function('__pocketDiagnostics().performance.previousConnection?.stats.received > 0')
    disconnected = page.evaluate('__pocketDiagnostics().performance.previousConnection')
    assert disconnected['source'] == 'usb' and disconnected['stats']['state'] == 'disconnected'
    assert disconnected['stats']['sent'] > 0

    # A failed next attempt returns to Simulator, but its bounded diagnostic
    # snapshot must retain the cause after the active transport is released.
    page.locator('#pp-usb').click()
    page.evaluate('__pocketFixture.reject(new DOMException("Synthetic permission denied", "NotAllowedError"))')
    page.wait_for_function('__pocketDiagnostics().mode === "sim"')
    page.wait_for_function('__pocketDiagnostics().performance.previousConnection?.stats.lastError === "Synthetic permission denied"')
    failed = page.evaluate('__pocketDiagnostics().performance.previousConnection')
    assert page.evaluate('__pocketDiagnostics().transport') is None
    assert failed['stats']['received'] == 0 and 'Synthetic permission denied' in failed['reason']
    result = page.evaluate('({opens: __pocketFixture.opens, closes: __pocketFixture.closes, requests: __pocketFixture.requests, writes: __pocketFixture.writes, maxChannel: __pocketFixture.maxChannel, signals: __pocketFixture.signals})')
    return {**result, 'empty_take_preserves_previous': True, 'recenter_preserves_held_gestures': held_after,
            'released_samples_until_motion': released_samples,
            'retained_disconnect': disconnected, 'retained_failed_attempt': failed}


def late_import_case(page):
    page.evaluate(r"""() => {
      const original = File.prototype.text;
      window.__pocketOriginalFileText = original;
      window.__pocketDelayedFiles = {};
      File.prototype.text = function() {
        if (this.name.startsWith('delayed-')) {
          return new Promise((resolve, reject) => {
            window.__pocketDelayedFiles[this.name] = () => original.call(this).then(resolve, reject);
          });
        }
        return original.call(this);
      };
    }""")

    def begin(name, data):
        page.locator('#pp-file').set_input_files({
            'name': name, 'mimeType': 'application/json',
            'buffer': json.dumps(data).encode('utf-8'),
        })
        page.wait_for_function('name => typeof __pocketDelayedFiles[name] === "function"', arg=name)

    def complete(name):
        page.evaluate('name => __pocketDelayedFiles[name]()', name)
        page.wait_for_function('document.querySelector("#pp-file").value === ""')

    begin('delayed-source.json', fixture_recording())
    page.locator('#pp-sim').click()
    complete('delayed-source.json')
    page.wait_for_function('document.querySelector("#pp-status").textContent.includes("import cancelled")')
    assert page.evaluate('__pocketDiagnostics().mode') == 'sim'
    assert page.evaluate('__pocketDiagnostics().replay') is None

    # File completion is deliberately deferred. A newer Record action owns the
    # session even when the older file is at the accepted 18,000-sample limit.
    large = fixture_recording()
    large['frames'] = [{'ms': index * 33, 'sample': large['frames'][0]['sample']} for index in range(18000)]
    begin('delayed-new-take.json', large)
    page.locator('#pp-roll').evaluate('''node => {
      node.value = '27'; node.dispatchEvent(new Event('input', {bubbles: true}));
    }''')
    if page.locator('#pp-recording').get_attribute('open') is None:
        page.locator('#pp-recording > summary').click()
    page.locator('#pp-record').click()
    page.wait_for_function('__pocketDiagnostics().recording.samples >= 3')
    recording_status = page.locator('#pp-status').inner_text()
    complete('delayed-new-take.json')
    assert page.evaluate('__pocketDiagnostics().mode') == 'sim'
    assert page.evaluate('__pocketDiagnostics().replay') is None
    assert page.evaluate('__pocketDiagnostics().recording.active')
    assert page.locator('#pp-status').inner_text() == recording_status
    page.locator('#pp-record').click()
    recorded_samples = page.evaluate('__pocketDiagnostics().recording.samples')
    with page.expect_download() as preserved:
        page.locator('#pp-export').click()
    exported = json.loads(Path(preserved.value.path()).read_text(encoding='utf-8'))
    assert len(exported['frames']) == recorded_samples < 18000
    assert all(frame['sample']['roll'] == 27 for frame in exported['frames'])

    # These are synthetic lifecycle events and delayed I/O; the controller,
    # replay timeline and ordinary rendering callbacks remain real.
    begin('delayed-inactive.json', fixture_recording())
    page.evaluate('window.dispatchEvent(new Event("blur"))')
    assert page.evaluate('__pocketDiagnostics().suspended')
    complete('delayed-inactive.json')
    assert not page.evaluate('__pocketDiagnostics().replay.playing')
    assert page.evaluate('__pocketDiagnostics().replay.position') == 0
    page.evaluate('window.dispatchEvent(new Event("focus"))')
    page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
    assert not page.evaluate('__pocketDiagnostics().suspended')
    assert not page.evaluate('__pocketDiagnostics().replay.playing')
    assert page.evaluate('__pocketDiagnostics().replay.position') == 0
    assert page.evaluate('__pocketDiagnostics().motion') == {'x': 0, 'y': 0, 'twist': 0, 'magnitude': 0}
    page.locator('#pp-play').click()
    page.wait_for_function('__pocketDiagnostics().replay.playing && __pocketDiagnostics().replay.position > 0')
    page.locator('#pp-sim').click()
    page.evaluate('''() => {
      File.prototype.text = __pocketOriginalFileText;
      delete window.__pocketOriginalFileText; delete window.__pocketDelayedFiles;
    }''')
    return {'source_change_cancelled': True, 'new_recording_preserved_and_exported': recorded_samples,
            'maximum_pending_import_frames': 18000, 'inactive_import_waits_for_play': True,
            'driver': 'Synthetic delayed File.text and blur/focus events; real controller, replay and export.'}


def playback_speed_cases(page):
    trace = fixture_recording()
    page.locator('#pp-file').set_input_files({
        'name': 'speed-fixture.json', 'mimeType': 'application/json',
        'buffer': json.dumps(trace).encode('utf-8'),
    })
    page.wait_for_function('__pocketDiagnostics().mode === "replay"')
    for index, value in enumerate(('0.25', '0.5', '1', '2')):
        page.locator('#pp-rate').select_option(value)
        page.wait_for_function('rate => __pocketDiagnostics().replay.rate === rate', arg=float(value))
        # syncReplayControls runs on the UI refresh. Fractional options must
        # survive canonical Number -> String conversion instead of going blank.
        page.wait_for_timeout(200)
        assert page.locator('#pp-rate').input_value() == value
        page.locator('#pp-play-take').click()
        assert page.evaluate('__pocketDiagnostics().replay.rate') == float(value)
        page.locator('#pp-play').click()
        assert not page.evaluate('__pocketDiagnostics().replay.playing')
        page.locator('#pp-play').click()
        assert page.evaluate('__pocketDiagnostics().replay.playing')
        trace['frames'][-1]['ms'] = 11000 + index * 1000
        page.locator('#pp-file').set_input_files({
            'name': f'speed-{index}.json', 'mimeType': 'application/json',
            'buffer': json.dumps(trace).encode('utf-8'),
        })
        page.wait_for_function('''expected => {
            const replay = __pocketDiagnostics().replay;
            return replay?.duration === expected.duration && replay.rate === expected.rate;
        }''', arg={'duration': trace['frames'][-1]['ms'], 'rate': float(value)})
        assert page.locator('#pp-rate').input_value() == value
    page.locator('#pp-sim').click()
    return {'rates': [0.25, 0.5, 1, 2], 'refresh_preserves_selection': True,
            'take_restart': True, 'pause_resume': True, 'file_restart': True}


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
    page.locator('#pp-test-start').focus()
    page.keyboard.press('Enter')
    page.wait_for_function('__pocketDiagnostics().ledSource === "test-pixel"')
    assert page.evaluate('document.activeElement.id') == 'pp-test-stop'
    occupied = page.evaluate('''() => {
      const lit = id => {
        const data = document.getElementById(id).getContext('2d').getImageData(0, 0, 8, 8).data;
        return Array.from({length: 64}, (_, i) => i).filter(i => data[i * 4] || data[i * 4 + 1] || data[i * 4 + 2]);
      };
      return {logical: lit('pp-led'), wire: lit('pp-wire')};
    }''')
    assert occupied == {'logical': [0], 'wire': [7]}, occupied
    page.keyboard.press('Enter')
    assert not page.evaluate('__pocketDiagnostics().companion.testing')
    assert page.evaluate('document.activeElement.id') == 'pp-test-start'
    page.keyboard.press('Enter')
    assert page.evaluate('__pocketDiagnostics().companion.testing')
    # Layout changes cancel the running test rather than leaving a misleading
    # smoothed pixel trail or silently extending the five-second bound.
    page.locator('#pp-mirror-x').check()
    assert not page.evaluate('__pocketDiagnostics().companion.testing')
    assert page.evaluate('document.activeElement.id') == 'pp-mirror-x'
    page.locator('#pp-test-start').click()
    page.wait_for_function('__pocketDiagnostics().companion.testing')
    page.wait_for_function('!__pocketDiagnostics().companion.testing', timeout=7500)
    page.wait_for_function('__pocketDiagnostics().ledSource !== "test-pixel"')
    assert page.evaluate('document.activeElement.id') == 'pp-test-start'
    # Automatic expiry returns focus only if Stop still owns it. It must not
    # interrupt a user who has continued into another control.
    page.keyboard.press('Enter')
    page.locator('#pp-composition').focus()
    page.wait_for_function('!__pocketDiagnostics().companion.testing', timeout=7500)
    assert page.evaluate('document.activeElement.id') == 'pp-composition'
    page.locator('#pp-test-start').click()
    page.wait_for_function('__pocketDiagnostics().companion.testing')
    page.locator('#pp-sim').click()
    assert not page.evaluate('__pocketDiagnostics().companion.testing')
    return {'logical_pixel': occupied['logical'], 'rotated_wire_pixel': occupied['wire'], 'five_second_expiry': True,
            'source_change_cancels': True, 'start_stop_keyboard_focus': True,
            'expiry_preserves_current_focus': True}


def action_focus_cases(page):
    page.locator('#pp-presets > summary').click()
    page.locator('#pp-preset-name').fill('Keyboard recovery fixture')
    page.locator('#pp-save-new').click()
    page.locator('#pp-delete-preset').focus()
    page.keyboard.press('Enter')
    assert page.evaluate('document.activeElement.id') == 'pp-undo-delete'
    page.keyboard.press('Enter')
    assert page.evaluate('document.activeElement.id') == 'pp-saved'
    assert page.locator('#pp-saved option:checked').text_content() == 'Keyboard recovery fixture'
    assert page.locator('#pp-export-deleted').is_hidden()

    # Filling the freed slot must not strand the retained deleted snapshot or
    # silently replace another saved setup. Export remains available at 24.
    original_id = page.locator('#pp-saved').input_value()
    original_composition = int(page.locator('#pp-composition').input_value())
    for index in range(23):
        page.locator('#pp-preset-name').fill(f'Capacity fixture {index}')
        page.locator('#pp-save-new').click()
    page.locator('#pp-saved').select_option(original_id)
    page.locator('#pp-delete-preset').focus()
    page.keyboard.press('Enter')
    assert page.evaluate('document.activeElement.id') == 'pp-undo-delete'
    replacement_composition = (original_composition + 1) % 12
    page.locator('#pp-composition').select_option(str(replacement_composition))
    page.locator('#pp-preset-name').fill('New after deletion')
    page.locator('#pp-save-new').click()
    assert page.evaluate('__pocketDiagnostics().presetCount') == 24
    assert page.locator('#pp-undo-delete').is_disabled()
    assert page.locator('#pp-export-deleted').is_visible()
    assert 'full (24 presets)' in page.locator('#pp-deleted-info').text_content()
    assert 'Keyboard recovery fixture' in page.locator('#pp-deleted-info').text_content()

    # A denied download request reports the error and retains the snapshot for
    # another explicit attempt. Only the browser download API is stubbed here.
    page.evaluate('''() => {
      const original = URL.createObjectURL;
      window.__restorePresetExport = () => { URL.createObjectURL = original; };
      URL.createObjectURL = () => { throw new Error('Synthetic export failure'); };
    }''')
    try:
        page.locator('#pp-export-deleted').focus()
        page.keyboard.press('Enter')
        assert page.locator('#pp-status').text_content() == 'Synthetic export failure'
        assert page.evaluate('document.activeElement.id') == 'pp-export-deleted'
        assert page.evaluate('__pocketDiagnostics().presetCount') == 24
    finally:
        page.evaluate('__restorePresetExport()')
    with page.expect_download() as deleted_export:
        page.keyboard.press('Enter')
    deleted = json.loads(Path(deleted_export.value.path()).read_text(encoding='utf-8'))
    assert deleted['schema'] == 'pocket-studio-preset-v1'
    assert deleted['name'] == 'Keyboard recovery fixture'
    assert deleted['preset']['composition'] == original_composition
    assert page.evaluate('__pocketDiagnostics().composition') == replacement_composition
    assert page.evaluate('__pocketDiagnostics().presetCount') == 24
    assert page.locator('#pp-export-deleted').is_visible()
    assert page.evaluate('document.activeElement.id') == 'pp-export-deleted'

    # Delay only PNG encoding completion, using the real captured frame, to
    # observe the busy state deterministically and exercise duplicate Enter.
    page.evaluate('''() => {
      const encode = HTMLCanvasElement.prototype.toBlob;
      window.__captureEncodingCalls = 0;
      HTMLCanvasElement.prototype.toBlob = function(...args) {
        window.__captureEncodingCalls++;
        window.__completeCaptureEncoding = () => {
          HTMLCanvasElement.prototype.toBlob = encode;
          encode.apply(this, args);
        };
      };
    }''')
    page.locator('#pp-shot').focus()
    page.keyboard.press('Enter')
    page.wait_for_function('typeof __completeCaptureEncoding === "function"')
    assert page.locator('#pp-shot').get_attribute('aria-disabled') == 'true'
    assert page.evaluate('document.activeElement.id') == 'pp-shot'
    page.keyboard.press('Enter')
    assert page.evaluate('__captureEncodingCalls') == 1
    with page.expect_download() as capture:
        page.evaluate('__completeCaptureEncoding()')
    assert Path(capture.value.path()).read_bytes().startswith(b'\x89PNG\r\n\x1a\n')
    page.wait_for_function('document.querySelector("#pp-shot").getAttribute("aria-disabled") === "false"')
    assert page.evaluate('document.activeElement.id') == 'pp-shot'
    return {'delete_undo_keyboard_focus': True, 'full_library_deleted_preset_export': True,
            'export_failure_retains_deleted_snapshot': True, 'async_capture_focus': True,
            'busy_capture_ignores_repeat_enter': True, 'capture_encoding_fixture': 'completion delayed; genuine terminal frame'}


def named_load_ownership_case(page):
    # Use an existing named entry so the later capacity/conflict case retains
    # its exact 24-entry setup. Only the older file's read is deferred.
    selected = page.locator('#pp-saved option').nth(1).get_attribute('value')
    entry = page.evaluate('''id => JSON.parse(localStorage.getItem('pocket-studio-library-v1'))
      .entries.find(entry => entry.id === id)''', selected)
    older = {'schema': 'pocket-studio-preset-v1', 'name': 'Older delayed setup',
             'preset': {**entry['preset'], 'composition': (entry['preset']['composition'] + 2) % 12}}
    page.evaluate('''() => {
      const original = File.prototype.text;
      window.__namedLoadFile = {original};
      File.prototype.text = function() {
        if (this.name !== 'delayed-named-load.json') return original.call(this);
        return new Promise((resolve, reject) => {
          __namedLoadFile.complete = () => original.call(this).then(resolve, reject);
        });
      };
    }''')
    try:
        page.locator('#pp-preset-file').set_input_files({
            'name': 'delayed-named-load.json', 'mimeType': 'application/json',
            'buffer': json.dumps(older).encode('utf-8'),
        })
        page.wait_for_function('typeof __namedLoadFile.complete === "function"')
        page.locator('#pp-saved').select_option(selected)
        page.locator('#pp-load-preset').click()
        expected = page.evaluate('''() => ({
          composition: Number(document.querySelector('#pp-composition').value),
          scale: Number(document.querySelector('#pp-scale').value),
          stored: JSON.parse(localStorage.getItem('pocket-studio-v2')),
          status: document.querySelector('#pp-status').textContent,
        })''')
        assert expected['composition'] == entry['preset']['composition']
        assert expected['scale'] == entry['preset']['scale']
        assert expected['stored'] == entry['preset']
        page.evaluate('__namedLoadFile.complete()')
        page.wait_for_function('document.querySelector("#pp-preset-file").value === ""')
        actual = page.evaluate('''() => ({
          composition: Number(document.querySelector('#pp-composition').value),
          scale: Number(document.querySelector('#pp-scale').value),
          stored: JSON.parse(localStorage.getItem('pocket-studio-v2')),
          status: document.querySelector('#pp-status').textContent,
        })''')
        assert actual == expected
        assert page.evaluate('__pocketDiagnostics().mode') == 'sim'
        assert page.evaluate('__pocketDiagnostics().replay') is None
    finally:
        page.evaluate('''() => {
          File.prototype.text = __namedLoadFile.original;
          delete window.__namedLoadFile;
        }''')
    return {'driver': 'Deferred File.text; real named Load UI, controller and localStorage.',
            'newer_named_setup_and_persisted_state_preserved': True, 'loaded_status_preserved': True}


def keybed_pointer_focus_case(page):
    if page.locator('#controls-window').is_hidden():
        page.locator('#restore-controls').click()
        page.wait_for_function('document.activeElement.id === "dock-controls"')
    if page.locator('#pp-collapse').get_attribute('aria-expanded') == 'false':
        page.locator('#pp-collapse').click()
    key = page.locator('.keycap[data-key="Q"]')
    target = key.locator('strong')
    target.scroll_into_view_if_needed()
    page.locator('#pp-preset-name').focus()
    assert page.evaluate('document.activeElement.id') == 'pp-preset-name'
    box = target.bounding_box()
    assert box is not None
    point = {'x': box['x'] + box['width'] / 2, 'y': box['y'] + box['height'] / 2}
    assert page.evaluate('''({x, y}) => document.elementFromPoint(x, y)
      ?.closest('.keycap')?.dataset.key''', point) == 'Q'
    before = page.evaluate('''() => ({
      keydowns: Number(document.querySelector('#terminal').dataset.keydownCount || 0),
      frequency: __plasmaMetrics.worker.freqY,
    })''')
    page.mouse.move(point['x'], point['y'])
    try:
        # No intervening panel/toolbar click may release Studio focus for us.
        page.mouse.down()
        assert key.evaluate('button => document.activeElement === button')
        assert page.evaluate('Number(document.querySelector("#terminal").dataset.keydownCount)') == before['keydowns'] + 1
        changed = page.wait_for_function('''before => {
          const worker = __plasmaMetrics.worker;
          return worker.freqY > before ? {frequency: worker.freqY, action: worker.lastAction} : false;
        }''', arg=before['frequency'], timeout=10000).json_value()
    finally:
        page.mouse.up()
    page.wait_for_function('__plasmaMetrics.worker.lastAction === "up:81"')
    assert not key.evaluate('button => button.classList.contains("is-active")')
    page.locator('#dock-controls').click()
    return {'studio_to_keybed_pointer_focus': True, 'nested_key_label_target': True,
            'frequency_before': before['frequency'], 'frequency_after': changed['frequency'],
            'worker_release_acknowledgement': 'up:81', 'key_active_style_released': True}


def preset_storage_conflict_case(page, url, page_error, observe_crashes):
    # Reuse the existing browser/context. The second same-origin document loads
    # only the real library model and localStorage; it starts no Pyodide worker.
    selected = page.locator('#pp-saved option').nth(1).get_attribute('value')
    initial_count = page.evaluate('__pocketDiagnostics().presetCount')
    assert initial_count == 24
    target = urlsplit(url)
    peer_url = urlunsplit(target._replace(path='/__pocketplasma__/preset-library-peer', query='', fragment=''))
    peer = page.context.new_page()
    peer.on('pageerror', page_error)
    observe_crashes(peer)
    try:
        peer.route(peer_url, lambda route: route.fulfill(
            status=200, content_type='text/html', body='<!doctype html><title>Preset storage peer fixture</title>',
        ))
        peer.goto(peer_url, wait_until='domcontentloaded')
        external = peer.evaluate('''async ({moduleUrl, selected}) => {
          const {PresetLibrary, DEFAULT_PRESET, LIBRARY_KEY} = await import(moduleUrl);
          const library = new PresetLibrary(localStorage);
          const removed = library.remove(selected);
          const added = library.save('Other document setup', {...DEFAULT_PRESET, composition: 11});
          return {stored: localStorage.getItem(LIBRARY_KEY), persisted: library.persisted,
            removed: removed.name, added: added.id, count: library.entries.length};
        }''', {'moduleUrl': urljoin(url, 'pocket/studio.mjs'), 'selected': selected})
        assert external['persisted'] and external['count'] == initial_count
    finally:
        peer.close()
    page.bring_to_front()
    page.wait_for_function('!__pocketDiagnostics().suspended')

    def stored_unchanged():
        assert page.evaluate('localStorage.getItem("pocket-studio-library-v1")') == external['stored']

    page.locator('#pp-saved').select_option(selected)
    page.locator('#pp-composition').select_option('4')
    page.locator('#pp-preset-name').fill('Local replacement')
    page.locator('#pp-replace-preset').click()
    stored_unchanged()
    assert page.locator('#pp-library-label').inner_text() == 'Presets in this tab'
    assert page.locator('#pp-preset-count').inner_text() == '24 in this tab'
    assert 'session only' in page.locator('#pp-status').inner_text()
    assert page.locator('#pp-library-note').is_visible()
    assert 'changed elsewhere' in page.locator('#pp-library-note').inner_text()
    replacement_scale = float(page.locator('#pp-scale').input_value())

    # Writes to the independent current-setup and matrix keys must not dismiss
    # the named-library conflict or promote local entries to "saved" status.
    page.locator('#pp-scale').focus()
    page.keyboard.press('Home')
    page.keyboard.press('ArrowRight')
    assert float(page.locator('#pp-scale').input_value()) == 0.55
    page.locator('#pp-reset-layout').click()
    assert page.locator('#pp-library-note').is_visible()
    assert 'changed elsewhere' in page.locator('#pp-library-note').inner_text()
    stored_unchanged()
    with page.expect_download() as current:
        page.locator('#pp-export-preset').click()
    current_preset = json.loads(Path(current.value.path()).read_text(encoding='utf-8'))
    assert current_preset['preset']['scale'] == 0.55

    page.locator('#pp-delete-preset').click()
    assert page.locator('#pp-preset-count').inner_text() == '23 in this tab'
    assert 'from this tab only' in page.locator('#pp-status').inner_text()
    with page.expect_download() as deleted:
        page.locator('#pp-export-deleted').click()
    deleted_preset = json.loads(Path(deleted.value.path()).read_text(encoding='utf-8'))
    assert deleted_preset['name'] == 'Local replacement'
    assert deleted_preset['preset']['composition'] == 4
    page.locator('#pp-undo-delete').click()
    assert page.locator('#pp-preset-count').inner_text() == '24 in this tab'
    assert 'session only' in page.locator('#pp-status').inner_text()
    stored_unchanged()

    page.locator('#pp-composition').select_option('1')
    page.locator('#pp-load-preset').click()
    assert page.locator('#pp-composition').input_value() == '4'
    with page.expect_download() as retained:
        page.locator('#pp-export-preset').click()
    retained_preset = json.loads(Path(retained.value.path()).read_text(encoding='utf-8'))
    assert retained_preset['preset']['composition'] == 4
    assert retained_preset['preset']['scale'] == replacement_scale
    assert page.locator('#pp-library-note').is_visible()

    page.locator('#pp-delete-preset').click()
    page.locator('#pp-composition').select_option('2')
    page.locator('#pp-preset-name').fill('New local only')
    page.locator('#pp-save-new').click()
    assert page.locator('#pp-saved option:checked').text_content() == 'New local only'
    assert page.locator('#pp-preset-count').inner_text() == '24 in this tab'
    assert 'session only' in page.locator('#pp-status').inner_text()
    stored_unchanged()
    return {
        'driver': 'Primary real Studio UI; secondary same-origin actual PresetLibrary/localStorage document without a renderer.',
        'scope': 'Sequential stale-snapshot detection, not simultaneous-write atomicity.',
        'stored_library_sha256': hashlib.sha256(external['stored'].encode()).hexdigest(),
        'stored_entries': external['count'], 'session_entries': 24,
        'replace_delete_undo_save_preserve_external_library': True,
        'current_then_deleted_and_loaded_local_presets_exported': True,
        'independent_setup_and_matrix_saves_preserve_warning': True,
    }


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

    # Opening a donor panel must transfer focus into it; minimizing must return
    # focus to a visible toolbar control. Exercise both pointer and keyboard
    # activation, including Tab into the panel's own controls.
    keyboard_panels = []
    for restore, dock, panel in [
        ('#restore-controls', '#dock-controls', '#controls-window'),
        ('#restore-energy', '#dock-energy', '#energy-panel'),
        ('#restore-lut', '#dock-lut', '#lut-window'),
    ]:
        if not page.locator(restore).is_visible():
            assert_pointer_reachable(page, dock)
        assert_pointer_reachable(page, restore)
        assert page.locator(panel).is_visible()
        page.wait_for_function('id => document.activeElement.id === id', arg=dock[1:])
        page.keyboard.press('Tab')
        assert page.locator(panel).evaluate('(panel) => panel.contains(document.activeElement)')
        page.keyboard.press('Shift+Tab')
        assert page.evaluate('document.activeElement.id') == dock[1:]
        page.keyboard.press('Enter')
        page.wait_for_function('id => document.activeElement.id === id', arg=restore[1:])
        assert page.locator(panel).is_hidden()
        page.keyboard.press('Enter')
        page.wait_for_function('id => document.activeElement.id === id', arg=dock[1:])
        assert_pointer_reachable(page, dock)
        assert page.locator(panel).is_hidden()
        page.wait_for_function('id => document.activeElement.id === id', arg=restore[1:])
        keyboard_panels.append(panel[1:])
    if page.locator('#pp-collapse').get_attribute('aria-expanded') == 'false':
        page.locator('#pp-collapse').click()
    page.locator('#pp-palette').focus()
    page.keyboard.press('Enter')
    page.wait_for_function('document.activeElement.id === "dock-lut"')
    page.keyboard.press('Enter')
    page.wait_for_function('document.activeElement.id === "restore-lut"')
    page.locator('#pp-collapse').click()

    # Small CSS viewports represent reflow/compact-height constraints. This
    # does not claim that deviceScaleFactor emulates actual browser zoom.
    compact = []
    for width, height in ((320, 568), (320, 256), (320, 240), (640, 280)):
        page.set_viewport_size({'width': width, 'height': height})
        page.wait_for_function('''() => {
          const field = document.querySelector('#plasma-window').getBoundingClientRect();
          const studio = document.querySelector('#pocket-controller').getBoundingClientRect();
          return field.bottom + 7 <= studio.top;
        }''')
        page.locator('#pp-composition').focus()
        bounds = page.wait_for_function('''() => {
          const body = document.querySelector('#pp-body').getBoundingClientRect();
          const control = document.querySelector('#pp-composition').getBoundingClientRect();
          const measured = {width: innerWidth, height: innerHeight, bodyHeight: body.height,
            horizontalOverflow: document.documentElement.scrollWidth > innerWidth,
            focusedControlVisible: control.top >= body.top - 1 && control.bottom <= body.bottom + 1
              && document.elementFromPoint(control.x + control.width / 2, control.y + control.height / 2)?.id === 'pp-composition'};
          return measured.focusedControlVisible ? measured : false;
        }''', timeout=5000).json_value()
        assert not bounds['horizontalOverflow'], bounds
        assert bounds['bodyHeight'] >= 40 and bounds['focusedControlVisible'], bounds
        compact.append(bounds)
        if screenshot and (width, height) == (320, 240):
            screenshot.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(screenshot.with_name(screenshot.stem + '-compact.png')))
    page.set_viewport_size({'width': 390, 'height': 844})
    if screenshot:
        screenshot.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(screenshot))
    measured = page.evaluate('''() => ({
      viewport: {width: innerWidth, height: innerHeight},
      field: document.querySelector('#plasma-window').getBoundingClientRect().toJSON(),
      studio: document.querySelector('#pocket-controller').getBoundingClientRect().toJSON(),
      toolbar: {width: document.querySelector('.plasma-toolbar').clientWidth, scrollWidth: document.querySelector('.plasma-toolbar').scrollWidth},
    })''')
    return {**measured, 'keyboard_panel_focus': keyboard_panels, 'palette_keyboard_focus': True,
            'compact_viewports': compact}


def diagnostics_export_case(page):
    page.locator('#pp-diagnostics > summary').click()
    page.wait_for_function('''() => {
      const measured = __pocketDiagnostics().performance;
      return measured?.browserWindow?.ready && measured.workerWindow.durationMs > 0;
    }''')
    before = page.evaluate('__plasmaMetrics.presentedFrames')
    page.locator('#pp-export-diagnostics').focus()
    with page.expect_download() as exported:
        page.keyboard.press('Enter')
    assert page.evaluate('document.activeElement.id') == 'pp-export-diagnostics'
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
    manifest = page.evaluate('''async () => {
      const response = await fetch(new URL('../POCKETPLASMA_PROVENANCE.json', location.href));
      return response.json();
    }''')
    assert report['source']['integrationTree'] == manifest.get('integration_tree')
    assert report['source']['integrationDirty'] == manifest.get('integration_dirty')
    if report['source']['integrationDirty'] is True:
        assert 'local changes present' in page.locator('#pp-diag-source').text_content()
    elif report['source']['integrationDirty'] is False:
        assert 'clean checkout' in page.locator('#pp-diag-source').text_content()
    assert measured['transport'] is None
    assert measured['previousConnection']['stats']['lastError'] == 'Synthetic permission denied'
    assert 'Synthetic permission denied' in page.locator('#pp-diag-previous').text_content()
    page.locator('#pp-restart-metrics').click()
    assert not page.evaluate('__pocketDiagnostics().performance.browserWindow.ready')
    return {
        'exported_schema': report['schema'], 'source': report['source'],
        'worker_window_ms': worker['durationMs'], 'worker_window_frames': worker['frames'],
        'browser_window_ms': measured['browserWindow']['durationMs'],
        'presented_frames': measured['browserWindow']['counts']['presentedFrames'],
        'measurement_restart': True,
        'keyboard_focus_after_export': True,
    }


def stage_entry_case(page):
    page.wait_for_function('document.body.classList.contains("pocket-stage-active")')
    assert page.locator('#pp-stage-exit').is_visible()
    assert page.locator('#pp-collapse').get_attribute('aria-expanded') == 'false'
    assert page.evaluate('document.fullscreenElement') is None
    page.locator('#pp-stage-exit').focus()
    page.keyboard.press('Enter')
    page.wait_for_function('!document.body.classList.contains("pocket-stage-active")')
    assert page.locator('#pp-stage').is_visible()

    # Entering from a keyboard control must move focus out of the body that is
    # about to collapse, then restore it to that control on explicit exit.
    page.locator('#pp-stage').focus()
    page.keyboard.press('Enter')
    page.wait_for_function('document.activeElement.id === "pp-stage-exit"')
    page.keyboard.press('Enter')
    page.wait_for_function('document.activeElement.id === "pp-stage"')
    assert page.locator('#pp-stage-exit').is_hidden()
    page.wait_for_function('!document.querySelector("#plasma-window").classList.contains("is-resizing")')

    # Escape in Stage must use the same restore path as the explicit button;
    # the donor's ordinary Escape action resets point size and window geometry.
    page.locator('#pp-fit').click()
    assert not page.evaluate('document.body.classList.contains("pocket-studio-layout")')
    page.locator('#pt-input').fill('18')
    page.locator('#pt-input').press('Enter')
    workspace_state = '''() => {
      const rect = document.querySelector('#plasma-window').getBoundingClientRect();
      return {point: document.querySelector('#pt-input').value,
        rect: [rect.x, rect.y, rect.width, rect.height],
        panels: ['controls-window', 'energy-panel', 'lut-window'].map(
          id => Boolean(document.getElementById(id).getClientRects().length))};
    }'''
    before_stage = page.evaluate(workspace_state)
    page.locator('#pp-stage').click()
    page.wait_for_function('document.body.classList.contains("pocket-stage-active")')
    page.wait_for_function('!document.querySelector("#plasma-window").classList.contains("is-resizing")')
    page.keyboard.down('Escape')
    page.wait_for_function('!document.body.classList.contains("pocket-stage-active")')
    page.keyboard.down('Escape')  # A held-key repeat must not reset the restored workspace.
    page.keyboard.up('Escape')
    assert page.locator('#pp-stage-exit').is_hidden()
    assert page.locator('#pp-stage').is_visible()
    after_stage = page.evaluate(workspace_state)
    assert after_stage['point'] == before_stage['point'] == '18'
    assert after_stage['panels'] == before_stage['panels']
    assert all(abs(left - right) <= 1 for left, right in zip(before_stage['rect'], after_stage['rect']))
    assert page.evaluate('document.activeElement.id') == 'pp-stage'

    # A focused LUT editor must not swallow Stage exit, or lose its selection
    # to its own Escape listener. Outside Stage that editor keeps its shortcut.
    page.locator('#pp-stage').click()
    page.wait_for_function('!document.querySelector("#plasma-window").classList.contains("is-resizing")')
    page.locator('#pp-collapse').click()
    page.locator('#pp-palette').click()
    page.wait_for_function('document.activeElement.id === "dock-lut"')
    page.locator('#lut-all').click()
    assert page.locator('.lut-cell.is-selected').count() == 256
    page.keyboard.press('Escape')
    page.wait_for_function('!document.body.classList.contains("pocket-stage-active")')
    assert page.locator('#pt-input').input_value() == '18'
    assert page.locator('.lut-cell.is-selected').count() == 256
    page.locator('#lut-all').focus()
    page.keyboard.press('Escape')
    assert page.locator('.lut-cell.is-selected').count() == 0
    assert page.locator('#pt-input').input_value() == '18'

    # A fresh Escape away from the editor retains the donor's normal reset.
    page.locator('#pp-stage').focus()
    page.keyboard.press('Escape')
    assert page.locator('#pt-input').input_value() == '24'
    assert page.locator('#controls-window').is_visible()
    assert page.locator('#energy-panel').is_visible()
    assert page.locator('#lut-window').is_hidden()
    page.locator('#pp-fit').click()
    return {'explicit_url': True, 'visible_exit': True, 'keyboard_focus_returns': True,
            'stage_escape_preserves_workspace_and_lut_selection': True,
            'held_escape_exits_once': True, 'outside_stage_donor_escape_preserved': True,
            'browser_fullscreen_used': False}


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


def startup_failure_cases(browser, url, external, screenshot=None, observe_crashes=None):
    results = {}
    for fault in ('terminal_asset_404', 'python_loader_rejected'):
        context = guarded_context(browser, url, external)
        if fault == 'terminal_asset_404':
            context.route('**/web/assets/xterm/xterm.mjs', lambda route: route.fulfill(
                status=404, content_type='text/javascript', body='/* deliberately missing test asset */',
            ))
        else:
            # Exercise the actual worker startup rejection path without a
            # network dependency or a second Python/WASM instance.
            context.route('**/web/assets/pyodide/pyodide.mjs', lambda route: route.fulfill(
                status=200, content_type='text/javascript',
                body='export async function loadPyodide() { throw new Error("Synthetic Python startup failure"); }',
            ))
        page = context.new_page()
        if observe_crashes:
            observe_crashes(page)
        observed_errors = []
        page.on('pageerror', lambda error: observed_errors.append(str(error)))
        try:
            page.goto(url, wait_until='domcontentloaded')
            page.wait_for_function('window.__pocketDiagnostics?.().rendererState?.state === "failed"')
            assert page.locator('#pp-renderer-failure').is_visible()
            assert page.locator('#pp-engine').text_content() == 'Renderer unavailable'
            assert not page.evaluate('__pocketDiagnostics().plasmaReady')
            if fault == 'terminal_asset_404':
                assert 'could not load its terminal' in page.locator('#pp-renderer-error').text_content()
                assert all('xterm.mjs' in error for error in observed_errors), observed_errors
            else:
                assert 'Synthetic Python startup failure' in page.locator('#pp-renderer-error').text_content()
                assert page.evaluate('__pocketPlasmaBridge.diagnostics().lifecycle.state') == 'failed'
                assert not observed_errors, observed_errors
            if screenshot:
                screenshot.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(screenshot.with_name(screenshot.stem + '-' + fault + '.png')))

            origin = page.evaluate('performance.timeOrigin')
            page.locator('#pp-roll').fill('35')
            page.wait_for_function('__pocketDiagnostics().motion.x > .5')
            page.wait_for_function('__pocketDiagnostics().ledSource === "procedural fallback"')
            page.locator('#pp-recording > summary').click()
            page.locator('#pp-record').click()
            page.wait_for_function('__pocketDiagnostics().recording.samples >= 3')
            page.locator('#pp-record').click()
            with page.expect_download() as saved:
                page.locator('#pp-export').click()
            take = json.loads(Path(saved.value.path()).read_text(encoding='utf-8'))
            assert len(take['frames']) >= 3 and take['initialState']['schema'] == 'pocket-mapper-state-v1'

            page.locator('#pp-presets > summary').click()
            page.locator('#pp-preset-name').fill('Renderer recovery')
            page.locator('#pp-save-new').click()
            assert page.evaluate('__pocketDiagnostics().presetCount') == 1
            page.locator('#pp-renderer-diagnostics').click()
            assert page.locator('#pp-diagnostics').get_attribute('open') is not None
            with page.expect_download() as exported:
                page.locator('#pp-export-diagnostics').click()
            report = json.loads(Path(exported.value.path()).read_text(encoding='utf-8'))
            assert report['measurements']['rendererStatus']['state'] == 'failed'
            assert report['measurements']['browserWindow'] is None
            assert page.evaluate('performance.timeOrigin') == origin
            assert page.evaluate('__pocketDiagnostics().recording.samples') == len(take['frames'])
            results[fault] = {'renderer_status': report['measurements']['rendererStatus'],
                              'recorded_samples': len(take['frames']), 'preset_saved': True,
                              'diagnostics_exported': True, 'page_reloaded': False,
                              'expected_import_errors': observed_errors}
        except Exception:
            print(json.dumps({'fault': fault, 'page_errors': observed_errors,
                              **failure_observation(page)}, indent=2), flush=True)
            raise
        finally:
            context.close()
    return results


def run(url, browser_name='chromium', screenshot=None):
    external, errors, crashes, disconnects = [], [], [], []
    closing = False
    def page_error(error):
        errors.append(str(error))
        print('PAGE ERROR: ' + str(error), flush=True)

    def lifecycle_event(kind, target):
        observed = {'event': kind, 'at': datetime.now(timezone.utc).isoformat()}
        if kind == 'page_crash':
            observed['url'] = target.url
            crashes.append(observed)
        elif not closing:
            disconnects.append(observed)
        else:
            return
        print('BROWSER LIFECYCLE: ' + json.dumps(observed), flush=True)

    def observe_crashes(page):
        page.on('crash', lambda crashed: lifecycle_event('page_crash', crashed))

    with sync_playwright() as playwright:
        browser = getattr(playwright, browser_name).launch(headless=True)
        browser.on('disconnected', lambda disconnected: lifecycle_event('browser_disconnected', disconnected))
        try:
            context = guarded_context(browser, url, external)
            context.add_init_script('(' + FAKE_USB + ')()')
            page = context.new_page()
            page.on('pageerror', page_error)
            observe_crashes(page)
            wait_ready(page, url)
            assert not page.evaluate('document.body.classList.contains("pocket-stage-active")')
            device = synthetic_device_cases(page)
            print('PASS synthetic device interruptions and retained diagnostics', flush=True)
            imports = late_import_case(page)
            speeds = playback_speed_cases(page)
            print('PASS imports and all four playback speeds', flush=True)
            matrix = matrix_preview_cases(page)
            diagnostics = diagnostics_export_case(page)
            action_focus = action_focus_cases(page)
            print('PASS matrix commissioning and source-aware export', flush=True)
            named_load = named_load_ownership_case(page)
            keybed_focus = keybed_pointer_focus_case(page)
            print('PASS named Load ownership and Studio-to-Keybed pointer focus', flush=True)
            storage_conflict = preset_storage_conflict_case(page, url, page_error, observe_crashes)
            print('PASS same-origin stale preset recovery with one renderer', flush=True)
            mobile = mobile_donor_cases(page, screenshot)
            context.close()
            context = guarded_context(browser, url, external)
            context.add_init_script('''
              Object.defineProperty(window, 'localStorage', {get() {throw new DOMException('Denied', 'SecurityError');}});
              Object.defineProperty(navigator, 'serial', {value: undefined});
            ''')
            page = context.new_page()
            page.on('pageerror', page_error)
            observe_crashes(page)
            target = urlsplit(url)
            query = [(key, value) for key, value in parse_qsl(target.query) if key != 'stage']
            stage_url = urlunsplit(target._replace(query=urlencode([*query, ('stage', '1')])))
            wait_ready(page, stage_url)
            stage = stage_entry_case(page)
            denied_storage = denied_storage_case(page)
            print('PASS Stage keyboard recovery and unavailable-storage fallback', flush=True)
            context.close()
            startup = startup_failure_cases(browser, url, external, screenshot, observe_crashes)
            print('PASS failed-start recovery with usable motion, presets and exports', flush=True)
            assert not errors, errors
            assert not crashes and not disconnects, [crashes, disconnects]
            assert not external, external
            return {
                'browser': browser_name + ' headless', 'browser_version': browser.version,
                'physical_hardware_tested': False, 'device_fixture': 'synthetic ReadableStream/WritableStream CDC',
                'synthetic_device': device, 'late_import_cancelled': True,
                'replay_import_ownership': imports,
                'playback_speeds': speeds,
                'matrix_preview': matrix,
                'diagnostics_export': diagnostics,
                'action_focus': action_focus,
                'named_load_import_ownership': named_load,
                'keybed_pointer_focus': keybed_focus,
                'preset_storage_conflict': storage_conflict,
                'stage_entry': stage,
                'startup_failures': startup,
                'mobile_donor_controls': mobile, 'denied_storage': denied_storage,
                'page_errors': errors, 'external_requests': external,
                'page_crashes': crashes, 'unexpected_browser_disconnects': disconnects,
            }
        except Exception:
            print(json.dumps({'page_errors': errors, 'page_crashes': crashes,
                              'unexpected_browser_disconnects': disconnects,
                              **failure_observation(page)}, indent=2), flush=True)
            with contextlib.suppress(Exception):
                if screenshot:
                    screenshot.parent.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(screenshot.with_name(screenshot.stem + '-failure.png')), timeout=2000)
            raise
        finally:
            closing = True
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
