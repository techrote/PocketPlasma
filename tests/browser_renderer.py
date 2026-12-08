"""Optional real-Pyodide/xterm regression. No CEF, USB or hardware assertions."""
import argparse
import json
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


def run(url, offline=False):
    origin = '{0.scheme}://{0.netloc}/'.format(urlsplit(url))
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={'width': 1440, 'height': 960}, service_workers='block')
        external, errors = [], []
        if offline:
            def route(request):
                if request.request.url.startswith((origin, 'data:', 'blob:')):
                    request.continue_()
                else:
                    external.append(request.request.url)
                    request.abort()
            context.route('**/*', route)
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(url, wait_until='domcontentloaded', timeout=90000)
        page.wait_for_function("window.__pocketPlasmaBridge?.ready && window.__plasmaMetrics?.presentedFrames > 10", timeout=120000)
        page.wait_for_function("window.__pocketPlasmaBridge.sampleLed() !== null", timeout=10000)
        page.wait_for_function("window.__plasmaMetrics.worker?.pocket", timeout=10000)
        assert page.evaluate("['toString','__proto__','invalid'].every(key => window.__pocketPlasmaBridge.command(key) === false)")

        # Explicit UI commands must work while Studio, rather than the viewport,
        # owns keyboard focus. Their synthetic keypress predecessor lost them.
        first_lut = page.evaluate('window.__plasmaMetrics.worker.activeLut')
        page.locator('#pp-next').click()
        page.wait_for_function('(before) => window.__plasmaMetrics.worker.activeLut !== before', arg=first_lut)
        next_lut = page.evaluate('window.__plasmaMetrics.worker.activeLut')
        page.locator('#pp-prev').click()
        page.wait_for_function('(before) => window.__plasmaMetrics.worker.activeLut !== before', arg=next_lut)
        assert page.evaluate('window.__plasmaMetrics.worker.activeLut') == first_lut
        before_frequency = page.evaluate('window.__plasmaMetrics.worker.freqY')
        page.locator('#pp-next').focus()
        page.keyboard.press('q')
        frame = page.evaluate('window.__plasmaMetrics.presentedFrames')
        page.wait_for_function('(frame) => window.__plasmaMetrics.presentedFrames > frame + 80', arg=frame, timeout=15000)
        assert page.evaluate('window.__plasmaMetrics.worker.freqY') == before_frequency

        # Interrupted selection and complete-frame capture exercise the actual
        # staged worker, not a substituted preview field.
        for mode in (3, 8, 11, 0):
            page.locator('#pp-composition').select_option(str(mode))
        page.wait_for_function('window.__plasmaMetrics.worker.pocket.mode === 0 && window.__plasmaMetrics.worker.pocket.blend === 1', timeout=15000)
        capture = page.evaluate("""async () => {
            const frame = await window.__pocketPlasmaBridge.captureAsync();
            return frame && {width:frame.width,height:frame.height,bytes:frame.rgb.length,valid:frame.validPixels};
        }""")
        assert capture and capture['bytes'] == capture['width'] * capture['height'] * 3
        assert capture['valid'] == capture['width'] * capture['height']
        missed = page.evaluate("""async () => {
            let misses=0;
            for(let index=0;index<100;index++) {
                if(window.__pocketPlasmaBridge.sampleLed() === null) misses++;
                await new Promise(resolve=>setTimeout(resolve,5));
            }
            return misses;
        }""")
        assert missed == 0, missed

        # Temporarily stop only the controller's refreshes. A real worker timer
        # must neutralize its last valid transient motion without that UI clock.
        expiration = page.evaluate("""() => {
            const bridge=window.__pocketPlasmaBridge;
            window.__rendererTestBridge=bridge;
            window.__pocketPlasmaBridge={...bridge,motion:()=>false};
            bridge.motion({x:1,y:0,twist:.5,magnitude:1});
            return bridge.diagnostics().expiredMotionCount;
        }""")
        page.wait_for_function('(count) => window.__rendererTestBridge.diagnostics().expiredMotionCount > count', arg=expiration, timeout=5000)
        page.evaluate('window.__pocketPlasmaBridge=window.__rendererTestBridge; delete window.__rendererTestBridge')
        diagnostics = page.evaluate('window.__pocketPlasmaBridge.diagnostics()')
        assert diagnostics['ledSample']['inspectedCells'] <= 1024
        assert diagnostics['controlErrors'] == 0, diagnostics['lastControlError']
        metrics = page.evaluate('window.__plasmaMetrics')

        # A stopped renderer must not be labelled as a forever-live LED source.
        assert len(page.workers) == 1
        page.workers[0].evaluate('self.close()')
        page.wait_for_function('window.__pocketPlasmaBridge.sampleLed() === null', timeout=5000)
        assert not errors, errors
        assert not external, external
        result = {'browser': browser.version, 'offline': offline, 'capture': capture,
                  'live_sample_misses': missed, 'diagnostics': diagnostics, 'metrics': metrics,
                  'worker_expiry_verified': True, 'stopped_renderer_sample_expired': True,
                  'scope': 'Chromium/Pyodide/xterm only; no CEF, serial device or hardware test.'}
        print(json.dumps(result))
        browser.close()
        return result


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--url', default='http://127.0.0.1:8000/web/')
    cli.add_argument('--offline', action='store_true')
    args = cli.parse_args()
    run(args.url, args.offline)
