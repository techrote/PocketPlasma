"""Optional matched-grid real Pyodide -> ANSI -> xterm comparison; never a CI gate.

Both exact revisions are staged with the same local assets and a small identical
measurement adapter. No vendor source or working checkout is modified.
"""
import argparse
import functools
import hashlib
import http.server
import io
import json
import os
import platform
import statistics
import subprocess
import sys
import tarfile
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASELINE = 'f2bf69ccfc2b1287c5b898bd4e1260b17955aa82'
ADAPTER = r"""
/* POCKET_BENCHMARK_ONLY: identical adapter appended to both generated sites. */
(() => {
  const bridge = window.__pocketPlasmaBridge;
  // Freeze controller motion/composition changes while retaining its real
  // render/sampling activity. The test uses the original typed bridge below.
  window.__pocketPlasmaBridge = Object.create(bridge, {
    motion:{value:()=>false}, composition:{value:()=>bridge.ready},
  });
  function prepareLayout(){
    document.body.classList.remove('pocket-studio-layout');
    for(const panel of [controlsWindow,energyPanel,lutWindow]) panel.hidden=true;
    const studio=document.getElementById('pocket-controller');
    if(studio)studio.style.visibility='hidden';
    for(const [key,value] of Object.entries({left:'0px',top:'0px',width:(innerWidth-32)+'px',height:(innerHeight-32)+'px',transform:'none'}))
      plasmaWindow.style.setProperty(key,value,'important');
    setCharacterSize(12,false,false);setTerminalLetterSpacing(0);
  }
  prepareLayout();
  let active=null, expected=null, dimensions=null, paused=false, renderEvents=0;
  terminal.onRender(()=>{renderEvents+=1;});
  function observeAnimation(timestamp){
    if(!active)return;
    if(active.previousAnimation!==null&&active.animationIntervals.length<2000)
      active.animationIntervals.push(timestamp-active.previousAnimation);
    active.previousAnimation=timestamp;
    active.animationHandle=requestAnimationFrame(observeAnimation);
  }
  const donorWrite=terminal.write.bind(terminal);
  terminal.write=function(data,callback){
    const started=performance.now();
    donorWrite(data,()=>{
      if(active&&active.writes.length<2000)active.writes.push(performance.now()-started);
      callback?.();
    });
  };
  worker.addEventListener('message',({data})=>{
    if(data.type==='resizePaused')paused=true;
    if(data.type==='resizeCommitted')paused=false;
    if(data.type==='metrics'&&active&&active.metrics.length<128)
      active.metrics.push({at:performance.now(),...data.metrics});
    if(data.type==='frame'&&expected){
      const plain=data.frame.replace(/\x1b\[[0-?]*[ -/]*[@-~]/g,'');
      const lines=plain.split('\r\n');
      if(lines.length===expected.lines&&lines.every(line=>line.length===expected.columns)){
        dimensions={...expected};expected=null;
      }
    }
  });
  window.__pocketBenchmark=Object.freeze({
    configure(mode,columns,lines){
      prepareLayout();
      active=null;dimensions=null;expected={columns,lines};paused=false;
      bridge.motion({x:0,y:0,twist:0,magnitude:0});bridge.composition(mode,1,1);
      worker.postMessage({type:'fps',fps:60});
      beginVisualGeometryChange();finishVisualGeometryChange({columns,lines});
    },
    pause(){worker.postMessage({type:'resizePause'});},
    state(){return {ready:bridge.ready,paused,dimensions,terminal:{columns:terminal.cols,lines:terminal.rows}};},
    begin(){
      active={started:performance.now(),presented:metrics.presentedFrames,
        received:metrics.receivedFrames,dropped:metrics.droppedFrames,renderEvents,
        metrics:[],writes:[],animationIntervals:[],previousAnimation:null};
      active.animationHandle=requestAnimationFrame(observeAnimation);
    },
    end(){
      const capture=active;active=null;
      cancelAnimationFrame(capture.animationHandle);
      delete capture.animationHandle;delete capture.previousAnimation;
      return {...capture,elapsedMs:performance.now()-capture.started,
        presented:metrics.presentedFrames-capture.presented,received:metrics.receivedFrames-capture.received,
        dropped:metrics.droppedFrames-capture.dropped,renderEvents:renderEvents-capture.renderEvents,dimensions,
        graphics:window.__pocketGraphics?.status()||{requested:'dom',active:'dom'}};
    },
  });
})();
"""


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT, text=True).strip()


def prepare_revision(ref, label, work, assets, webgl_assets=None):
    sha = git('rev-parse', f'{ref}^{{commit}}')
    source = work / (label + '-source')
    source.mkdir()
    archive = subprocess.check_output(['git', 'archive', '--format=tar', sha], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(source, filter='data')
    site = work / 'sites' / label
    subprocess.run([sys.executable, str(source / 'tools/prepare.py'), '--output', str(site), '--assets', str(assets)],
                   check=True, cwd=source, stdout=subprocess.DEVNULL)
    experiment = None
    if webgl_assets is not None:
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from tools.graphics_experiment import install
        experiment = install(site, webgl_assets)
    browser = site / 'web/plasma-browser.js'
    browser.write_text(browser.read_text(encoding='utf-8') + '\n' + ADAPTER, encoding='utf-8')
    return {'commit': sha, 'tree': git('rev-parse', f'{sha}^{{tree}}'),
            'python_hook_sha256': hashlib.sha256((source / 'web/pocket/python-hook.py').read_bytes()).hexdigest(),
            'worker_hook_sha256': hashlib.sha256((source / 'web/pocket/worker-hook.js').read_bytes()).hexdigest(),
            'graphics_experiment': experiment}, source


def configuration(source, destination):
    import configparser
    subprocess.run([sys.executable, str(source / 'vendor/plasmaterm/plasma_config_gen.py'), '0', '--output', str(destination)],
                   check=True, cwd=source, stdout=subprocess.DEVNULL)
    config = configparser.ConfigParser()
    config.read(destination)
    for key, value in {'freq-x': '.35', 'freq-y': '.45', 'radius': '.6', 'speed': '.6', 'hue-shift': '.6', 'fps': '60'}.items():
        config['config'][key] = value
    contents = io.StringIO()
    config.write(contents)
    return contents.getvalue()


def summarize(result):
    samples = result.pop('writes')
    animation = result.pop('animationIntervals')
    worker = result['metrics']
    if not worker:
        raise RuntimeError('measurement interval contained no worker metrics; increase --sample-ms')
    result['presented_fps'] = result['presented'] * 1000 / result['elapsedMs']
    result['produced_fps_median'] = statistics.median(sample['producedFps'] for sample in worker)
    result['compute_ms_median'] = statistics.median(sample['averageComputeMs'] for sample in worker)
    result['terminal_write_ms_median'] = statistics.median(samples) if samples else None
    result['terminal_write_ms_p95'] = sorted(samples)[int(.95 * (len(samples) - 1))] if samples else None
    result['terminal_write_samples'] = len(samples)
    result['render_event_fps'] = result['renderEvents'] * 1000 / result['elapsedMs']
    result['animation_callback_interval_ms_median'] = statistics.median(animation) if animation else None
    result['animation_callback_interval_ms_p95'] = sorted(animation)[int(.95 * (len(animation) - 1))] if animation else None
    result['animation_callback_samples'] = len(animation)
    return result


def performance_snapshot(session):
    values = {item['name']: item['value'] for item in session.send('Performance.getMetrics')['metrics']}
    return {name: values[name] for name in ('Timestamp', 'JSHeapUsedSize', 'JSHeapTotalSize', 'Nodes', 'Documents',
            'TaskDuration', 'ScriptDuration', 'LayoutDuration', 'RecalcStyleDuration') if name in values}


def resource_snapshot(session):
    result = {'processes': []}
    try:
        for process in session.send('SystemInfo.getProcessInfo')['processInfo']:
            item = {'type': process['type'], 'cpu_seconds': process['cpuTime']}
            try:
                statm = Path(f'/proc/{process["id"]}/statm').read_text().split()
                item['rss_kib'] = int(statm[1]) * os.sysconf('SC_PAGE_SIZE') // 1024
            except (OSError, ValueError, IndexError):
                pass
            result['processes'].append(item)
        available = next(line for line in Path('/proc/meminfo').read_text().splitlines() if line.startswith('MemAvailable:'))
        result['host_available_kib'] = int(available.split()[1])
    except Exception as error:
        result['unavailable'] = str(error)
    return result


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def run(args):
    assets = args.assets.resolve()
    results = []
    with tempfile.TemporaryDirectory(prefix='pocket-browser-benchmark-') as tmp:
        work = Path(tmp)
        before, source = prepare_revision(args.baseline, 'before', work, assets, args.webgl_assets)
        after, _ = prepare_revision(args.candidate, 'after', work, assets, args.webgl_assets)
        before['graphics_requested'], after['graphics_requested'] = args.graphics_before, args.graphics_after
        config = configuration(source, work / 'benchmark.conf')
        handler = functools.partial(QuietHandler, directory=str(work / 'sites'))
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        origin = f'http://127.0.0.1:{server.server_port}/'
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                browser_session = browser.new_browser_cdp_session()
                system_info = browser_session.send('SystemInfo.getInfo')['gpu']
                gpu = {'devices': system_info.get('devices', []),
                    'auxAttributes': {key: value for key, value in system_info.get('auxAttributes', {}).items()
                                      if key in ('glRenderer', 'glVendor', 'glVersion', 'displayType', 'passthroughCmdDecoder')}}
                pages, sessions, contexts, errors, blocked, crashes = [], [], [], [], [], []
                phase = {'phase': 'startup'}
                for label, renderer in (('before', args.graphics_before), ('after', args.graphics_after)):
                    context = browser.new_context(viewport={'width': 1280, 'height': 900}, service_workers='block')
                    context.add_init_script("localStorage.setItem('plasmaterm.web-v0.2b.config', " + json.dumps(config) + ');')
                    def route(request):
                        if request.request.url.startswith((origin, 'data:', 'blob:')):
                            request.continue_()
                        else:
                            blocked.append(request.request.url)
                            request.abort()
                    context.route('**/*', route)
                    page = context.new_page()
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    def crashed(_page=None, label=label):
                        crashes.append({'target': label, 'phase': dict(phase)})
                        args.output.parent.mkdir(parents=True, exist_ok=True)
                        args.output.write_text(json.dumps({'schema': 'pocket-browser-renderer-comparison-v1',
                            'status': 'crashed', 'before': before, 'after': after, 'crashes': crashes,
                            'results': results}, indent=2) + '\n', encoding='utf-8')
                    page.on('crash', crashed)
                    page.goto(origin + label + '/web/?graphics=' + renderer, wait_until='domcontentloaded', timeout=90000)
                    page.wait_for_function('window.__pocketBenchmark?.state().ready && window.__plasmaMetrics.presentedFrames > 3', timeout=120000)
                    if args.webgl_assets is not None:
                        page.wait_for_function('window.__pocketGraphics && !window.__pocketGraphics.status().pending', timeout=10000)
                        graphics = page.evaluate('window.__pocketGraphics.status()')
                        if graphics['active'] != renderer:
                            raise RuntimeError(f'requested {renderer} renderer unavailable: {graphics}')
                    page.evaluate('window.__pocketBenchmark.pause()')
                    page.wait_for_function('window.__pocketBenchmark.state().paused', timeout=10000)
                    session = context.new_cdp_session(page)
                    session.send('Performance.enable')
                    pages.append(page); sessions.append(session); contexts.append(context)
                for grid_index, (columns, lines) in enumerate(args.grids):
                    for mode in args.modes:
                        readings = [None, None]
                        for version in (0, 1) if (grid_index + mode) % 2 == 0 else (1, 0):
                            page = pages[version]
                            phase = {'columns': columns, 'rows': lines, 'mode': mode, 'version': version}
                            page.bring_to_front()
                            page.evaluate('([mode,columns,lines]) => window.__pocketBenchmark.configure(mode,columns,lines)', [mode, columns, lines])
                            page.wait_for_function('([columns,lines]) => {const state=window.__pocketBenchmark.state();return state.dimensions?.columns===columns&&state.dimensions?.lines===lines;}',
                                                   arg=[columns, lines], timeout=15000)
                            page.wait_for_timeout(args.warmup_ms)
                            before_performance = performance_snapshot(sessions[version])
                            page.evaluate('window.__pocketBenchmark.begin()')
                            page.wait_for_timeout(args.sample_ms)
                            readings[version] = summarize(page.evaluate('window.__pocketBenchmark.end()'))
                            expected_renderer = (args.graphics_before, args.graphics_after)[version]
                            if readings[version]['graphics']['active'] != expected_renderer:
                                raise RuntimeError(f'graphics changed during measurement: {readings[version]["graphics"]}')
                            after_performance = performance_snapshot(sessions[version])
                            readings[version]['main_thread_before'] = before_performance
                            readings[version]['main_thread_after'] = after_performance
                            page.evaluate('window.__pocketBenchmark.pause()')
                            page.wait_for_function('window.__pocketBenchmark.state().paused', timeout=10000)
                        result = {'columns': columns, 'rows': lines, 'mode': mode,
                                  'before': readings[0], 'after': readings[1],
                                  'compute_speedup': readings[0]['compute_ms_median'] / readings[1]['compute_ms_median']}
                        result['resources'] = resource_snapshot(browser_session)
                        results.append(result)
                        args.output.parent.mkdir(parents=True, exist_ok=True)
                        args.output.write_text(json.dumps({'schema': 'pocket-browser-renderer-comparison-v1',
                            'status': 'running', 'before': before, 'after': after, 'crashes': crashes, 'results': results}, indent=2) + '\n', encoding='utf-8')
                        print(f'{columns}x{lines} mode {mode:02}: compute {readings[0]["compute_ms_median"]:.3f} -> {readings[1]["compute_ms_median"]:.3f} ms; '
                              f'presented {readings[0]["presented_fps"]:.1f} -> {readings[1]["presented_fps"]:.1f} fps', flush=True)
                if errors or blocked or crashes:
                    raise RuntimeError({'page_errors': errors, 'external_requests': blocked, 'crashes': crashes})
                version = browser.version
                browser.close()
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=5)
    return {'schema': 'pocket-browser-renderer-comparison-v1', 'status': 'complete', 'before': before, 'after': after,
            'browser': 'Chromium ' + version, 'platform': platform.platform(),
            'gpu': gpu,
            'asset_manifest_sha256': hashlib.sha256((assets / 'MANIFEST.json').read_bytes()).hexdigest(),
            'measurement_adapter_sha256': hashlib.sha256(ADAPTER.encode()).hexdigest(),
            'benchmark_script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            'configuration_sha256': hashlib.sha256(config.encode()).hexdigest(),
            'warmup_ms': args.warmup_ms, 'sample_ms': args.sample_ms,
            'font_px': 12, 'viewport': {'width': 1280, 'height': 900}, 'target_fps': 60, 'motion': 'neutral',
            'scope': 'Real local-asset Pyodide/ANSI/xterm, matched fixed grids/font/config, hidden panels and frozen controller inputs; '
                     'inactive worker paused; alternating order. Presented counts are donor terminal.write completions, '
                     'not compositor paints. Render events and animation callbacks likewise do not establish compositor paints. '
                     'Linux headless observation, not CEF/Windows/hardware qualification.',
            'results': results}


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--baseline', default=BASELINE)
    cli.add_argument('--candidate', default='HEAD')
    cli.add_argument('--assets', type=Path, required=True)
    cli.add_argument('--webgl-assets', type=Path, help='Optional verified addon asset directory; stages identical graphics experiment in both pages')
    cli.add_argument('--graphics-before', choices=('dom', 'webgl'), default='dom')
    cli.add_argument('--graphics-after', choices=('dom', 'webgl'), default='dom')
    cli.add_argument('--output', type=Path, required=True)
    cli.add_argument('--warmup-ms', type=int, default=2000)
    cli.add_argument('--sample-ms', type=int, default=1200)
    cli.add_argument('--grids', default='80x30,120x40,160x50')
    cli.add_argument('--modes', default=','.join(str(index) for index in range(12)))
    args = cli.parse_args()
    try:
        args.grids = [tuple(map(int, grid.split('x'))) for grid in args.grids.split(',')]
        args.modes = [int(mode) for mode in args.modes.split(',')]
        if any(len(grid) != 2 or not 2 <= grid[0] <= 320 or not 2 <= grid[1] <= 240 for grid in args.grids):
            raise ValueError('grids must be 2..320 columns by 2..240 rows')
        if not args.modes or any(not 0 <= mode < 12 for mode in args.modes):
            raise ValueError('modes must be 0..11')
        if args.warmup_ms < 1000 or args.sample_ms < 1000:
            raise ValueError('warmup and sampling windows must be at least 1000 ms')
        if 'webgl' in (args.graphics_before, args.graphics_after) and args.webgl_assets is None:
            raise ValueError('WebGL measurements require --webgl-assets')
    except ValueError as error:
        cli.error(str(error))
    result = run(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
