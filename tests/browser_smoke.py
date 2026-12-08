"""Real Pyodide/xterm smoke with optional self-contained offline serving."""
import argparse
import contextlib
import json
import math
import struct
import sys
import threading
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


@contextlib.contextmanager
def serve(site):
    # This also works when invoked as `python tests/browser_smoke.py`: imports
    # otherwise start at tests/, not the repository root.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from tools.launch import create_server
    server = create_server(site, 0)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}/web/'
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=3)


CAPTURE = """() => {
    const frame = window.__pocketPlasmaBridge.capture();
    if (!frame) return null;
    let hash = 2166136261, lit = 0;
    for (const value of frame.rgb) { hash = Math.imul(hash ^ value, 16777619); if (value) lit++; }
    return {width: frame.width, height: frame.height, hash: hash >>> 0, lit};
}"""


def open_section(page, identifier):
    if not page.locator('#' + identifier).evaluate('(element) => element.open'):
        page.locator('#' + identifier + ' > summary').click()


def exercise_studio(page):
    """Exercise useful complete user flows with genuine generated/downloaded data."""
    open_section(page, 'pp-presets')
    page.locator('#pp-intensity').fill('1.35')
    page.locator('#pp-scale').fill('1.4')
    page.locator('#pp-preset-name').fill('Qualification preset')
    page.locator('#pp-save-new').click()
    assert page.evaluate('window.__pocketDiagnostics().presetCount') == 1
    selected = page.locator('#pp-saved').input_value()
    with page.expect_download() as exported:
        page.locator('#pp-export-preset').click()
    preset_bytes = Path(exported.value.path()).read_bytes()
    preset = json.loads(preset_bytes)
    assert preset['schema'] == 'pocket-studio-preset-v1' and preset['name'] == 'Qualification preset'
    page.locator('#pp-intensity').fill('0.2')
    page.locator('#pp-load-preset').click()
    assert page.locator('#pp-intensity').input_value() == '1.35'
    page.locator('#pp-delete-preset').click()
    assert page.evaluate('window.__pocketDiagnostics().presetCount') == 0
    page.locator('#pp-undo-delete').click()
    assert page.evaluate('window.__pocketDiagnostics().presetCount') == 1
    page.locator('#pp-scale').fill('0.5')
    page.locator('#pp-preset-file').set_input_files({'name': 'roundtrip-preset.json', 'mimeType': 'application/json', 'buffer': preset_bytes})
    page.wait_for_function("document.getElementById('pp-scale').value === '1.4'")

    page.locator('#pp-sim').click()
    page.locator('#pp-demo').select_option('orbit')
    open_section(page, 'pp-recording')
    page.locator('#pp-record').click()
    page.wait_for_function('window.__pocketDiagnostics().recording.duration > 1800 && window.__pocketDiagnostics().recording.samples > 25', timeout=10000)
    page.locator('#pp-record').click()
    with page.expect_download() as exported:
        page.locator('#pp-export').click()
    recording_bytes = Path(exported.value.path()).read_bytes()
    recording = json.loads(recording_bytes)
    assert recording['schema'] == 'pocket-motion-v1' and len(recording['frames']) > 25
    initial_state = recording.get('initialState')
    assert isinstance(initial_state, dict) and initial_state.get('schema') == 'pocket-mapper-state-v1'
    assert all(type(initial_state['filtered'][key]) in (int, float) and math.isfinite(initial_state['filtered'][key])
               for key in ('x', 'y', 'twist', 'magnitude'))
    assert all(a['ms'] <= b['ms'] for a, b in zip(recording['frames'], recording['frames'][1:]))
    page.locator('#pp-play-take').click()
    page.wait_for_function("window.__pocketDiagnostics().mode === 'replay' && window.__pocketDiagnostics().replay.playing")
    page.locator('#pp-play').click()
    page.wait_for_function('!window.__pocketDiagnostics().replay.playing')
    # This exact DOM-event/RAF ordering previously inverted the replay clock.
    page.locator('#pp-seek').fill('1000')
    page.locator('#pp-rate').select_option('2')
    page.locator('#pp-loop').check()
    page.locator('#pp-play').click()
    page.wait_for_function('window.__pocketDiagnostics().replay.playing && window.__pocketDiagnostics().replay.rate === 2 && window.__pocketDiagnostics().replay.position < 800', timeout=10000)
    assert page.evaluate('window.__pocketDiagnostics().replay.loop') is True
    page.locator('#pp-stop').click()
    page.wait_for_function('!window.__pocketDiagnostics().replay.playing && window.__pocketDiagnostics().replay.position === 0')
    assert page.evaluate('Object.values(window.__pocketDiagnostics().motion).every(v => v === 0)')
    page.locator('#pp-loop').uncheck()
    page.locator('#pp-sim').click()
    page.locator('#pp-file').set_input_files({'name': 'roundtrip-motion.json', 'mimeType': 'application/json', 'buffer': recording_bytes})
    page.wait_for_function("window.__pocketDiagnostics().mode === 'replay'")
    page.wait_for_function('!window.__pocketDiagnostics().replay.playing', timeout=10000)
    assert page.evaluate('Object.values(window.__pocketDiagnostics().motion).every(v => v === 0)')
    page.locator('#pp-sim').click()

    with page.expect_download() as capture:
        page.locator('#pp-shot').click()
    png = Path(capture.value.path()).read_bytes()
    assert png.startswith(b'\x89PNG\r\n\x1a\n')
    width, height = struct.unpack('>II', png[16:24])
    assert width >= 4 and height >= 4
    page.locator('#pp-stage').click()
    page.wait_for_function("document.getElementById('pp-stage-exit').hidden === false")
    page.locator('#pp-stage-exit').click()
    page.wait_for_function("document.getElementById('pp-stage-exit').hidden === true")
    return {'preset_id': selected, 'preset_name': preset['name'], 'recorded_samples': len(recording['frames']),
            'recorded_ms': recording['frames'][-1]['ms'], 'png_width': width, 'png_height': height,
            'preset_file_roundtrip': True, 'recording_file_roundtrip': True, 'replay_loop_seek_rate': True,
            'mapper_initial_state_recorded': True,
            'stage_recovery': True}


def run(url, offline=False, browser_name='chromium', screenshot=None):
    origin = urlsplit(url)
    if offline and (origin.scheme != 'http' or origin.hostname not in ('localhost', '127.0.0.1', '::1')):
        raise ValueError('offline smoke requires a loopback HTTP site')
    with sync_playwright() as playwright:
        browser = getattr(playwright, browser_name).launch(headless=True)
        try:
            context = browser.new_context(viewport={'width': 1280, 'height': 800}, service_workers='block', accept_downloads=True)
            external = []
            if offline:
                def route(request_route):
                    requested = urlsplit(request_route.request.url)
                    if ((requested.scheme, requested.netloc) == (origin.scheme, origin.netloc)
                            or requested.scheme in ('data', 'blob')):
                        request_route.continue_()
                    else:
                        external.append(request_route.request.url)
                        request_route.abort()
                context.route('**/*', route)
            page = context.new_page()
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(url, wait_until='domcontentloaded', timeout=90000)
            page.wait_for_function("window.__pocketDiagnostics?.().plasmaReady && window.__plasmaMetrics?.presentedFrames >= 3", timeout=120000)
            page.wait_for_function("window.__pocketDiagnostics().ledSource === 'live-xterm-background'", timeout=20000)
            page.locator('#pp-roll').fill('35')
            page.wait_for_function("window.__pocketDiagnostics().motion.x > .5", timeout=10000)
            page.locator('#pp-center').click()
            page.wait_for_function("Math.abs(window.__pocketDiagnostics().motion.x) < .02", timeout=10000)
            options = page.locator('#pp-composition option').evaluate_all('(options) => options.map(option => option.value)')
            assert len(options) >= 12, 'existing composition gallery was lost'
            samples = {}
            for value in options:
                page.locator('#pp-composition').select_option(value)
                before = page.evaluate('window.__plasmaMetrics.presentedFrames')
                page.wait_for_function('(n) => window.__plasmaMetrics.presentedFrames > n + 2', arg=before, timeout=20000)
                assert page.evaluate('window.__pocketDiagnostics().composition') == int(value)
                # Keep the exact sampled frame. A second evaluate can race the
                # next xterm write and legitimately return null.
                captured_handle = page.wait_for_function(CAPTURE, timeout=10000)
                captured = captured_handle.json_value()
                captured_handle.dispose()
                assert captured and captured['width'] > 0 and captured['height'] > 0 and captured['lit'] > 0
                samples[value] = captured
            page.locator('#pp-led-mode').select_option('palette')
            page.wait_for_function("window.__pocketDiagnostics().ledSource === 'palette'")
            page.locator('#pp-led-mode').select_option('live')
            page.wait_for_function("window.__pocketDiagnostics().ledSource === 'live-xterm-background'", timeout=20000)
            studio = exercise_studio(page)
            if screenshot:
                screenshot = Path(screenshot)
                screenshot.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(screenshot), full_page=True)
            page.reload(wait_until='domcontentloaded')
            page.wait_for_function("window.__pocketDiagnostics?.().plasmaReady && window.__plasmaMetrics?.presentedFrames >= 3", timeout=120000)
            assert page.evaluate('window.__pocketDiagnostics().composition') == int(options[-1])
            assert page.evaluate('window.__pocketDiagnostics().presetCount') == 1
            open_section(page, 'pp-presets')
            page.locator('#pp-saved').select_option(studio['preset_id'])
            page.locator('#pp-load-preset').click()
            assert page.locator('#pp-intensity').input_value() == '1.35'
            assert page.locator('#pp-scale').input_value() == '1.4'
            assert not errors, errors
            assert not external, external
            return {
                'browser': browser_name + ' headless', 'browser_version': browser.version,
                'offline': offline, 'external_requests': external, 'page_errors': errors,
                'composition_frames': samples,
                'studio': studio,
                'diagnostics': page.evaluate('window.__pocketDiagnostics()'),
                'metrics': page.evaluate('window.__plasmaMetrics'),
            }
        finally:
            browser.close()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    serving = cli.add_mutually_exclusive_group()
    serving.add_argument('--url', default='http://127.0.0.1:8000/web/')
    serving.add_argument('--site', type=Path, help='Serve a staged site on an available loopback port for this run')
    cli.add_argument('--offline', action='store_true')
    cli.add_argument('--browser', choices=('chromium', 'firefox'), default='chromium')
    cli.add_argument('--output', type=Path, help='Write the executed result as JSON')
    cli.add_argument('--screenshot', type=Path)
    args = cli.parse_args()
    with serve(args.site) if args.site else contextlib.nullcontext(args.url) as url:
        result = run(url, args.offline, args.browser, args.screenshot)
    text = json.dumps(result, indent=2, sort_keys=True, default=str) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding='utf-8')
    print(text, end='')


if __name__ == '__main__':
    main()
