"""Explicit real-browser smoke; never substitutes a mock for the Pyodide worker."""
import argparse
import json
from playwright.sync_api import sync_playwright

def run(url,offline=False):
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        context=browser.new_context(viewport={'width':1280,'height':800},service_workers='block')
        external=[]
        if offline:
            def route(r):
                if r.request.url.startswith('http://127.0.0.1:8000/') or r.request.url.startswith(('data:','blob:')):r.continue_()
                else:external.append(r.request.url);r.abort()
            context.route('**/*',route)
        page=context.new_page()
        errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(url,wait_until='domcontentloaded',timeout=90000)
        page.wait_for_function("window.__pocketDiagnostics?.().plasmaReady && window.__plasmaMetrics?.presentedFrames >= 3",timeout=120000)
        page.wait_for_function("window.__pocketDiagnostics().ledSource === 'live-xterm-background'",timeout=20000)
        page.locator('#pp-roll').fill('35')
        page.wait_for_function("window.__pocketDiagnostics().motion.x > .5",timeout=10000)
        for mode in range(12):
            page.locator('#pp-composition').select_option(str(mode))
            before=page.evaluate("window.__plasmaMetrics.presentedFrames")
            page.wait_for_function("(n)=>window.__plasmaMetrics.presentedFrames>n+2",arg=before,timeout=20000)
            assert page.evaluate("window.__pocketDiagnostics().composition")==mode
        page.locator('#pp-led-mode').select_option('palette')
        page.wait_for_function("window.__pocketDiagnostics().ledSource==='palette'")
        page.locator('#pp-led-mode').select_option('live')
        page.wait_for_function("window.__pocketDiagnostics().ledSource==='live-xterm-background'",timeout=20000)
        page.reload(wait_until='domcontentloaded')
        page.wait_for_function("window.__pocketDiagnostics?.().plasmaReady && window.__plasmaMetrics?.presentedFrames >= 3",timeout=120000)
        assert page.evaluate("window.__pocketDiagnostics().composition")==11
        assert not errors,errors
        assert not external,external
        print(json.dumps({'browser':'Chromium headless','diagnostics':page.evaluate("window.__pocketDiagnostics()"),'metrics':page.evaluate("window.__plasmaMetrics")},default=str))
        browser.close()
if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('--url',default='http://127.0.0.1:8000/web/')
    cli.add_argument('--offline',action='store_true')
    args=cli.parse_args()
    run(args.url,args.offline)
