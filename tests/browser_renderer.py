"""Optional real-Pyodide/xterm regression. No CEF, USB or hardware assertions."""
import argparse
import functools
import http.server
import json
import threading
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


def run(url, offline=False, chromium_channel='headless-shell'):
    origin = '{0.scheme}://{0.netloc}/'.format(urlsplit(url))
    with sync_playwright() as playwright:
        launch = {'headless': True}
        if chromium_channel == 'chromium':
            launch['channel'] = 'chromium'
        browser = playwright.chromium.launch(**launch)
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
        resize_capture = page.evaluate("""async () => {
            const bridge=window.__pocketPlasmaBridge, viewport=document.getElementById('terminal');
            const panel=document.getElementById('plasma-window'), style=panel.style;
            const previous=style.getPropertyValue('width'), priority=style.getPropertyPriority('width');
            const oldColumns=viewport.dataset.columns;
            const pending=new Promise((resolve,reject)=>{
                const timer=setTimeout(()=>{observer.disconnect();reject(Error('resize capture observation timed out'));},5000);
                const observer=new MutationObserver(async()=>{
                    if(viewport.dataset.columns===oldColumns)return;
                    observer.disconnect();clearTimeout(timer);
                    const immediate=bridge.capture();
                    const frame=await bridge.captureAsync(2500);
                    resolve({immediateUnavailable:immediate===null,frame:frame&&{
                        width:frame.width,height:frame.height,valid:frame.validPixels,bytes:frame.rgb.length}});
                });
                observer.observe(viewport,{attributes:true,attributeFilter:['data-columns']});
            });
            style.setProperty('width',Math.max(360,panel.getBoundingClientRect().width*.6)+'px','important');
            bridge.fitWorkspace();
            try{return await pending;}
            finally{
                if(previous)style.setProperty('width',previous,priority);else style.removeProperty('width');
                bridge.fitWorkspace();
                await new Promise(requestAnimationFrame);await new Promise(requestAnimationFrame);
            }
        }""")
        assert resize_capture['immediateUnavailable'], resize_capture
        resized = resize_capture['frame']
        assert resized and resized['valid'] == resized['width'] * resized['height'], resize_capture
        assert resized['width'] != capture['width'] and resized['bytes'] == resized['valid'] * 3
        page.wait_for_function('window.__pocketPlasmaBridge.sampleLed() !== null', timeout=10000)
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

        # Headless tabs do not provide a dependable OS-driven hide operation.
        # Only this visibility driver is synthetic: the adapter, worker, lease,
        # Pyodide computation, message acknowledgements and xterm remain real.
        visibility_pause = page.evaluate("""async () => {
            const bridge=window.__pocketPlasmaBridge;
            const descriptor=Object.getOwnPropertyDescriptor(document,'visibilityState');
            const hiddenDescriptor=Object.getOwnPropertyDescriptor(document,'hidden');
            let visibility='visible';
            const waitFor=async condition=>{
                const deadline=performance.now()+5000;
                while(!condition()){
                    if(performance.now()>deadline)throw Error('visibility transition timed out');
                    await new Promise(resolve=>setTimeout(resolve,10));
                }
            };
            Object.defineProperty(document,'visibilityState',{configurable:true,get:()=>visibility});
            Object.defineProperty(document,'hidden',{configurable:true,get:()=>visibility==='hidden'});
            const change=value=>{visibility=value;document.dispatchEvent(new Event('visibilitychange'));};
            try{
                const expiredBefore=bridge.diagnostics().expiredMotionCount;
                bridge.motion({x:1,y:0,twist:.5,magnitude:1});
                const hiddenAt=performance.now();
                change('hidden');
                await waitFor(()=>bridge.diagnostics().scheduling?.paused===true);
                const paused=bridge.diagnostics().scheduling;
                const captureHidden=await bridge.captureAsync(100);
                const sampleHidden=bridge.sampleLed();
                const motionRejected=bridge.motion({x:1,y:0,twist:.5,magnitude:1})===false;
                await waitFor(()=>bridge.diagnostics().expiredMotionCount>expiredBefore);
                const hiddenDurationMs=performance.now()-hiddenAt;
                change('visible');
                const immediateUnavailable=bridge.capture()===null;
                await waitFor(()=>bridge.diagnostics().scheduling?.visible===true
                    &&bridge.diagnostics().scheduling?.paused===false);
                const resumed=bridge.diagnostics().scheduling;
                const frame=await bridge.captureAsync(2500);
                return {driver:'synthetic Document.visibilityState/hidden and visibilitychange',
                    paused,resumed,hiddenDurationMs,motionRejected,immediateUnavailable,
                    hiddenCaptureUnavailable:captureHidden===null,hiddenSampleUnavailable:sampleHidden===null,
                    frame:frame&&{width:frame.width,height:frame.height,valid:frame.validPixels,bytes:frame.rgb.length}};
            }finally{
                if(descriptor)Object.defineProperty(document,'visibilityState',descriptor);
                else delete document.visibilityState;
                if(hiddenDescriptor)Object.defineProperty(document,'hidden',hiddenDescriptor);
                else delete document.hidden;
                document.dispatchEvent(new Event('visibilitychange'));
            }
        }""")
        assert visibility_pause['paused']['visible'] is False, visibility_pause
        assert visibility_pause['paused']['producedFramesAtChange'] == visibility_pause['resumed']['producedFramesAtChange'], visibility_pause
        for flag in ('motionRejected', 'immediateUnavailable', 'hiddenCaptureUnavailable', 'hiddenSampleUnavailable'):
            assert visibility_pause[flag], visibility_pause
        visible_frame = visibility_pause['frame']
        assert visible_frame and visible_frame['valid'] == visible_frame['width'] * visible_frame['height'], visibility_pause
        assert visible_frame['bytes'] == visible_frame['valid'] * 3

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
        result = {'passed': True, 'browser': browser.version, 'chromium_channel': chromium_channel,
                  'offline': offline, 'capture': capture, 'resize_capture': resize_capture,
                  'visibility_pause': visibility_pause,
                  'live_sample_misses': missed, 'diagnostics': diagnostics, 'metrics': metrics,
                  'worker_expiry_verified': True, 'stopped_renderer_sample_expired': True,
                  'scope': 'Chromium/Pyodide/xterm only; no CEF, serial device or hardware test.'}
        print(json.dumps(result))
        browser.close()
        return result


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--url', default='http://127.0.0.1:8000/web/')
    cli.add_argument('--site', type=Path, help='Serve this staged site through a temporary loopback server')
    cli.add_argument('--output', type=Path, help='Write the structured result, retaining a failure reason on error')
    cli.add_argument('--offline', action='store_true')
    cli.add_argument('--chromium-channel', choices=('headless-shell', 'chromium'), default='headless-shell')
    args = cli.parse_args()
    server = None
    if args.site:
        if not (args.site / 'web/index.html').is_file():
            cli.error('--site must contain web/index.html')
        class QuietHandler(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *values):
                pass
        handler = functools.partial(QuietHandler, directory=str(args.site.resolve()))
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        args.url = f'http://127.0.0.1:{server.server_port}/web/'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        result = run(args.url, args.offline, args.chromium_channel)
        if args.output:
            args.output.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    except Exception as error:
        if args.output:
            args.output.write_text(json.dumps({'passed': False, 'error': str(error)}, indent=2) + '\n', encoding='utf-8')
        raise
    finally:
        if server:
            server.shutdown(); server.server_close(); thread.join(timeout=5)
