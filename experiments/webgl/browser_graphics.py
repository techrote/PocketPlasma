"""Optional real xterm WebGL activation, buffer capture and fallback checks.

Run against a separately staged graphics experiment. Uses ordinary Chromium
launch settings; no GPU-enabling product flags or physical GPU claims.
"""
import argparse
import functools
import hashlib
import http.server
import json
import platform
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

CAPTURE = """async () => {
  const frame=await window.__pocketPlasmaBridge.captureAsync();
  return frame && {width:frame.width,height:frame.height,
    bytes:frame.rgb.length,valid:frame.validPixels};
}"""


def capture(page):
    result = page.evaluate(CAPTURE)
    assert result and result['valid'] == result['width'] * result['height'], result
    assert result['bytes'] == result['valid'] * 3, result
    assert page.evaluate('window.__pocketPlasmaBridge.sampleLed()?.length === 192')
    return result


def ready(page, url):
    page.goto(url, wait_until='domcontentloaded', timeout=90000)
    page.wait_for_function('window.__pocketPlasmaBridge?.ready && window.__plasmaMetrics?.presentedFrames > 10', timeout=120000)
    page.wait_for_function('window.__pocketGraphics && !window.__pocketGraphics.status().pending', timeout=15000)
    return page.evaluate('window.__pocketGraphics.status()')


def run(site, screenshots=None):
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass
    handler = functools.partial(QuietHandler, directory=str(site.resolve()))
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f'http://127.0.0.1:{server.server_port}/'
    errors, external = [], []
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(viewport={'width': 1280, 'height': 900}, service_workers='block')
            def local_only(route):
                if route.request.url.startswith((origin, 'data:', 'blob:')):
                    route.continue_()
                else:
                    external.append(route.request.url)
                    route.abort()
            context.route('**/*', local_only)
            page = context.new_page()
            page.on('pageerror', lambda error: errors.append(str(error)))
            initial = ready(page, origin + 'web/?graphics=webgl')
            if initial['active'] != 'webgl':
                raise RuntimeError(f'WebGL is unavailable with ordinary browser launch settings: {initial}')
            first_capture = capture(page)
            if screenshots:
                page.locator('#terminal .xterm-screen').screenshot(path=str(screenshots / 'graphics-webgl.png'))
            gpu = page.evaluate("""() => {
              for(const canvas of document.querySelectorAll('.xterm-screen canvas')) {
                const gl=canvas.getContext('webgl2');
                if(!gl)continue;
                const debug=gl.getExtension('WEBGL_debug_renderer_info');
                return {version:gl.getParameter(gl.VERSION),vendor:gl.getParameter(gl.VENDOR),
                  renderer:gl.getParameter(gl.RENDERER),
                  unmaskedVendor:debug?gl.getParameter(debug.UNMASKED_VENDOR_WEBGL):null,
                  unmaskedRenderer:debug?gl.getParameter(debug.UNMASKED_RENDERER_WEBGL):null};
              }
              return null;
            }""")
            assert gpu, 'actual xterm WebGL2 canvas unavailable'
            explicit_dom = page.evaluate("window.__pocketGraphics.select('dom')")
            assert explicit_dom['active'] == 'dom'
            dom_capture = capture(page)
            assert page.evaluate("window.__pocketGraphics.select('webgl')")['active'] == 'webgl'
            lost = page.evaluate("""() => {
              for(const canvas of document.querySelectorAll('.xterm-screen canvas')) {
                const gl=canvas.getContext('webgl2');
                const extension=gl?.getExtension('WEBGL_lose_context');
                if(extension){extension.loseContext();return true;}
              }
              return false;
            }""")
            assert lost, 'controlled context loss extension unavailable'
            page.wait_for_function('window.__pocketGraphics.status().contextLosses === 1 && window.__pocketGraphics.status().active === "dom"', timeout=12000)
            after_loss = page.evaluate('window.__pocketGraphics.status()')
            frame = page.evaluate('window.__plasmaMetrics.presentedFrames')
            page.wait_for_function('(frame) => window.__plasmaMetrics.presentedFrames > frame + 10', arg=frame, timeout=15000)
            loss_capture = capture(page)
            if screenshots:
                page.locator('#terminal .xterm-screen').screenshot(path=str(screenshots / 'graphics-dom-after-loss.png'))
            page.close()

            # A genuinely failed module request must leave the donor renderer usable.
            context.route('**/assets/webgl/addon-webgl.mjs', lambda route: route.abort())
            missing = context.new_page()
            missing.on('pageerror', lambda error: errors.append(str(error)))
            missing_status = ready(missing, origin + 'web/?graphics=webgl')
            assert missing_status['active'] == 'dom' and missing_status['fallbacks'] == 1, missing_status
            missing_capture = capture(missing)
            missing.close()

            # Separately deny WebGL contexts without changing production flags.
            context.unroute('**/assets/webgl/addon-webgl.mjs')
            unsupported = context.new_page()
            unsupported.on('pageerror', lambda error: errors.append(str(error)))
            unsupported.add_init_script("""(() => {
              const getContext=HTMLCanvasElement.prototype.getContext;
              HTMLCanvasElement.prototype.getContext=function(type,...options){
                if(type==='webgl2'||type==='webgl'||type==='experimental-webgl')return null;
                return getContext.call(this,type,...options);
              };
            })();""")
            unsupported_status = ready(unsupported, origin + 'web/?graphics=webgl')
            assert unsupported_status['active'] == 'dom' and unsupported_status['fallbacks'] == 1, unsupported_status
            unsupported_capture = capture(unsupported)
            assert not errors, errors
            assert not external, external
            result = {'schema': 'pocket-graphics-browser-regression-v1', 'passed': True,
                'browser': browser.version, 'platform': platform.platform(), 'gpu': gpu,
                'experiment': json.loads((site / 'GRAPHICS_EXPERIMENT.json').read_text()),
                'site_browser_sha256': hashlib.sha256((site / 'web/plasma-browser.js').read_bytes()).hexdigest(),
                'initial': initial, 'first_capture': first_capture, 'dom_capture': dom_capture,
                'after_context_loss': after_loss, 'loss_capture': loss_capture,
                'missing_module': missing_status, 'missing_capture': missing_capture,
                'unsupported_context': unsupported_status, 'unsupported_capture': unsupported_capture,
                'scope': 'Actual xterm and Pyodide with ordinary headless Chromium flags. Context loss extension and explicit failure fixtures only; no native CEF or physical GPU qualification.'}
            browser.close()
            return result
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--site', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--screenshots', type=Path)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    try:
        result = run(args.site, args.screenshots)
        args.output.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
        print(json.dumps(result, indent=2))
    except Exception as error:
        args.output.write_text(json.dumps({'passed': False, 'error': str(error)}, indent=2) + '\n', encoding='utf-8')
        raise
