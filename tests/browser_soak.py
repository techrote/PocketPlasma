"""Optional sustained real-browser qualification; never run as a default unit test.

A frozen, offline stage is exercised through its ordinary UI: a real bounded
motion take, repeated replay/import, gallery/scale/LUT changes, viewport changes,
Stage entry/exit and actual completed-cell captures. Raw observations retain the
source identity and elapsed wall time. Memory observations do not prove that an
application is leak-free, and no hardware or CEF is exercised here.
"""
import argparse
from contextlib import ExitStack
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import time
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from browser_smoke import serve, open_section

ROOT = Path(__file__).resolve().parents[1]


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    temporary.replace(path)


def stage_identity(site):
    metadata = json.loads((site / 'POCKETPLASMA_PROVENANCE.json').read_text(encoding='utf-8'))
    if not metadata.get('local_assets'):
        raise ValueError('The soak requires a verified stage with local runtime assets')
    files = {}
    for path in sorted(site.rglob('*')):
        if path.is_file():
            with path.open('rb') as stream:
                checksum = hashlib.file_digest(stream, 'sha256').hexdigest()
            files[path.relative_to(site).as_posix()] = checksum
    return {'manifest': metadata, 'staged_file_sha256': files}


def process_memory():
    """Observe this harness's descendants only, with shared-page caveat explicit."""
    processes = {}
    for path in Path('/proc').glob('[0-9]*/status'):
        try:
            values = dict(line.split(':', 1) for line in path.read_text().splitlines() if ':' in line)
            processes[int(path.parent.name)] = {
                'parent': int(values['PPid']), 'name': values['Name'].strip(),
                'rss_kib': int(values.get('VmRSS', '0 kB').split()[0]),
            }
        except (OSError, ValueError, KeyError):
            continue
    descendants, pending = set(), {os.getpid()}
    while pending:
        children = {pid for pid, item in processes.items() if item['parent'] in pending} - descendants
        descendants.update(children)
        pending = children
    rows = [{'pid': pid, **processes[pid]} for pid in sorted(descendants)]
    return {'descendant_rss_sum_kib': sum(row['rss_kib'] for row in rows), 'processes': rows,
            'note': 'RSS sum includes shared pages and the Playwright driver; not unique physical memory.'}


def storage_observation(output):
    usage = shutil.disk_usage(output)
    return {'total_bytes': usage.total, 'used_bytes': usage.used, 'free_bytes': usage.free,
            'scope': 'Filesystem containing evidence; shared activity can change usage independently of this run.'}


def host_memory_observation():
    """Linux host-visible pressure, not a per-process or per-container limit."""
    values = {}
    try:
        for line in Path('/proc/meminfo').read_text().splitlines():
            name, rest = line.split(':', 1)
            if name in ('MemTotal', 'MemAvailable', 'SwapTotal', 'SwapFree', 'Shmem'):
                values[name + '_kib'] = int(rest.split()[0])
    except (OSError, ValueError):
        return None
    oom_kills = None
    try:
        for line in Path('/proc/vmstat').read_text().splitlines():
            name, value = line.split()
            if name == 'oom_kill':
                oom_kills = int(value)
                break
    except (OSError, ValueError):
        pass
    return {'values': values, 'oom_kills_host_total': oom_kills,
            'scope': 'Host-visible memory and kernel OOM-kill counter; shared activity is included, victims are not identified, and cgroup limits may differ.'}


def capture(page):
    return page.evaluate("""async () => {
        const frame = await window.__pocketPlasmaBridge.captureAsync();
        if (!frame) return null;
        let hash = 2166136261;
        for (const value of frame.rgb) hash = Math.imul(hash ^ value, 16777619);
        return {width:frame.width,height:frame.height,valid:frame.validPixels,
          bytes:frame.rgb.length,hash:hash>>>0};
    }""")


def observe(page, started, cdp):
    values = page.evaluate("""() => ({diagnostics:window.__pocketDiagnostics(),
      metrics:window.__plasmaMetrics, runtime:window.__pocketPlasmaBridge.diagnostics(),
      time:performance.now(), visibility:document.visibilityState})""")
    values.update(elapsed_seconds=time.monotonic()-started, workers=len(page.workers), memory=process_memory())
    if cdp:
        values['main_thread'] = {row['name']: row['value'] for row in cdp.send('Performance.getMetrics')['metrics']}
        values['heap_scope'] = 'Chromium page/main-thread counters; excludes the Pyodide worker and is not total browser memory.'
    return values


def export_take(page, output):
    with page.expect_download() as pending:
        page.locator('#pp-export').click()
    payload = Path(pending.value.path()).read_bytes()
    value = json.loads(payload)
    assert value['schema'] == 'pocket-motion-v1'
    assert 0 < len(value['frames']) <= 18000
    assert value['frames'][-1]['ms'] <= 600000
    assert all(a['ms'] <= b['ms'] for a,b in zip(value['frames'],value['frames'][1:]))
    (output / 'simulated-motion-take.json').write_bytes(payload)
    return payload, {'samples':len(value['frames']), 'duration_ms':value['frames'][-1]['ms'],
                     'bytes':len(payload), 'initial_mapper_state': 'initialState' in value,
                     'sha256':hashlib.sha256(payload).hexdigest()}


def exercise_cycle(page, index, take, duration, result):
    # Always recover the regular workspace before finding normal UI controls.
    if page.locator('#pp-stage-exit').is_visible():
        page.locator('#pp-stage-exit').click()
    page.locator('#pp-composition').select_option(str(index % 12))
    page.locator('#pp-scale').fill(str((.5,1,1.5,2)[index % 4]))
    page.locator('#pp-intensity').fill(str((.5,1,1.5)[index % 3]))
    page.locator('#pp-next' if index % 2 else '#pp-prev').click()
    open_section(page, 'pp-recording')
    if index % 4 == 0:
        # Replace the whole replay object with the same real exported take. This
        # exercises releasing large mapped traces, not just an idle animation.
        # Pause the prior timeline so a rejected import cannot satisfy the new
        # timeline's playing-state assertion merely by retaining the old one.
        if page.evaluate('Boolean(window.__pocketDiagnostics().replay?.playing)'):
            page.locator('#pp-play').click()
        assert not page.evaluate('window.__pocketDiagnostics().replay.playing')
        page.locator('#pp-file').set_input_files({
            'name':f'soak-take-{index}.json','mimeType':'application/json','buffer':take})
        page.wait_for_function("document.getElementById('pp-file').value === ''", timeout=10000)
        imported = page.evaluate("""() => ({mode:window.__pocketDiagnostics().mode,
            replay:window.__pocketDiagnostics().replay,
            status:document.getElementById('pp-status').textContent})""")
        assert (imported['mode'] == 'replay' and imported['replay'] and imported['replay']['playing']
                and imported['status'].startswith('Motion replay running.')), imported
        result['large_take_imports'] += 1
    else:
        page.locator('#pp-play-take').click()
    page.wait_for_function("window.__pocketDiagnostics().mode === 'replay'", timeout=10000)
    page.locator('#pp-loop').check()
    page.locator('#pp-rate').select_option(('0.25','0.5','1','2')[index % 4])
    page.locator('#pp-seek').fill(str(round(duration * (.1,.3,.6,.85)[index % 4])))
    if not page.evaluate('window.__pocketDiagnostics().replay.playing'):
        page.locator('#pp-play').click()
    if index % 3 == 0:
        viewport = ((1280,800),(1440,960),(980,700),(390,844))[(index//3) % 4]
        page.set_viewport_size({'width':viewport[0],'height':viewport[1]})
        before = page.evaluate('window.__plasmaMetrics.presentedFrames')
        page.wait_for_function('(value) => window.__plasmaMetrics.presentedFrames > value + 4', arg=before, timeout=20000)
        result['viewport_changes'] += 1
    if index % 4 == 0:
        open_section(page, 'pp-companion')
        open_section(page, 'pp-matrix-setup')
        page.locator('#pp-test-start').click()
        page.wait_for_function('window.__pocketDiagnostics().companion.testing')
        page.wait_for_function('!window.__pocketDiagnostics().companion.testing', timeout=10000)
        result['matrix_expirations'] += 1
    if index % 5 == 0:
        page.locator('#pp-stage').click()
        page.wait_for_function("!document.getElementById('pp-stage-exit').hidden")
        result['stage_entries'] += 1
    before = page.evaluate('window.__plasmaMetrics.presentedFrames')
    page.wait_for_function('(value) => window.__plasmaMetrics.presentedFrames > value + 3', arg=before, timeout=20000)
    frame = capture(page)
    assert frame and frame['valid'] == frame['width'] * frame['height'], frame
    assert frame['bytes'] == frame['width'] * frame['height'] * 3
    result['captures'].append({'cycle':index,**frame})
    result['gallery_modes'].add(index % 12)


def run(args):
    output = args.output.resolve()
    output.mkdir(parents=True,exist_ok=True)
    if any((output / name).exists() for name in ('result.json', 'observations.jsonl', 'simulated-motion-take.json', 'final.png')):
        raise ValueError('Choose a new output directory; existing sustained evidence is retained')
    identity = stage_identity(args.site)
    source = identity['manifest'].get('integration_sha')
    if args.expected_source and source != args.expected_source:
        raise ValueError(f'Staged source {source} differs from expected {args.expected_source}')
    result = {
        'schema':'pocket-browser-soak-v1', 'status':'starting', 'source':source,
        'identity':identity, 'harness_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'requested_seconds':args.duration, 'record_seconds':args.record_seconds,
        'browser':args.browser, 'chromium_channel':args.chromium_channel if args.browser=='chromium' else None,
        'physical_hardware_tested':False, 'cef_tested':False,
        'errors':[], 'external_requests':[], 'crashes':0, 'browser_process_events':[], 'large_take_imports':0,
        'viewport_changes':0, 'stage_entries':0, 'matrix_expirations':0, 'captures':[], 'gallery_modes':set(),
        'observations':[], 'started_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
        'storage_at_start':storage_observation(output),
        'host_memory_at_start':host_memory_observation(),
    }
    def save():
        document={**result,'gallery_modes':sorted(result['gallery_modes'])}
        write_json(output/'result.json',document)
    save()
    started = None
    try:
        with serve(args.site) as url, sync_playwright() as playwright, ExitStack() as cleanup:
            origin=urlsplit(url)
            launch={'headless':True}
            if args.browser=='chromium' and args.chromium_channel=='chromium':launch['channel']='chromium'
            browser=getattr(playwright,args.browser).launch(**launch)
            cleanup.callback(browser.close)
            result['browser_version']=browser.version
            if args.browser == 'chromium':
                # Browser-level Target events retain the termination status and
                # code that Playwright's page crash callback does not expose.
                browser_cdp = browser.new_browser_cdp_session()
                def target_crashed(event):
                    result['browser_process_events'].append({
                        'event': 'Target.targetCrashed', 'details': event,
                        'utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                        'elapsed_seconds': time.monotonic()-started if started else None,
                        'host_memory': host_memory_observation(),
                    })
                    result['browser_process_events'] = result['browser_process_events'][-16:]
                    save()
                browser_cdp.on('Target.targetCrashed', target_crashed)
                browser_cdp.send('Target.setDiscoverTargets', {'discover': True})
            context=browser.new_context(viewport={'width':1280,'height':800},service_workers='block',accept_downloads=True)
            def guard(route):
                requested=urlsplit(route.request.url)
                if ((requested.scheme,requested.netloc)==(origin.scheme,origin.netloc)
                        or requested.scheme in ('data','blob')):
                    route.continue_()
                else:
                    result['external_requests'].append(route.request.url)
                    route.abort()
            context.route('**/*',guard)
            page=context.new_page()
            page.on('pageerror',lambda error:result['errors'].append(str(error)))
            def crashed(_):
                result['crashes']+=1
                result['status']='crashed'
                save()
            page.on('crash',crashed)
            page.goto(url,wait_until='domcontentloaded',timeout=90000)
            page.wait_for_function("window.__pocketDiagnostics?.().plasmaReady && window.__plasmaMetrics?.presentedFrames > 10",timeout=120000)
            page.wait_for_function("window.__plasmaMetrics.worker?.metricsWindowMs > 0",timeout=20000)
            cdp=context.new_cdp_session(page) if args.browser=='chromium' else None
            if cdp: cdp.send('Performance.enable')
            page.locator('#pp-demo').select_option('orbit')
            open_section(page,'pp-recording')
            page.locator('#pp-record').click()
            page.wait_for_function('window.__pocketDiagnostics().recording.active')
            started=time.monotonic()
            result['status']='running'
            next_sample=0.;next_action=args.record_seconds+5.;last_presented=None;last_progress=0.
            take=None;take_info=None;cycle=0;last_checkpoint=-60.
            with (output/'observations.jsonl').open('w',encoding='utf-8') as observations:
                while time.monotonic()-started < args.duration:
                    elapsed=time.monotonic()-started
                    if take is None and elapsed >= args.record_seconds:
                        active=page.evaluate('window.__pocketDiagnostics().recording.active')
                        if args.record_seconds >= 600 and active:
                            page.wait_for_function('!window.__pocketDiagnostics().recording.active',timeout=5000)
                        elif active:
                            page.locator('#pp-record').click()
                        take,take_info=export_take(page,output)
                        if args.record_seconds >= 600:
                            assert take_info['duration_ms']>=599000 or take_info['samples']==18000,take_info
                        result['take']={**take_info,'automatic_limit_exercised':args.record_seconds>=600}
                        page.locator('#pp-play-take').click()
                        page.locator('#pp-loop').check()
                        page.locator('#pp-rate').select_option('2')
                        next_action=elapsed+args.action_interval
                    if take is not None and elapsed >= next_action:
                        result['active_cycle']=cycle
                        try:
                            exercise_cycle(page,cycle,take,take_info['duration_ms'],result)
                        except Exception:
                            try:result['failure_observation']=observe(page,started,cdp)
                            except Exception:pass
                            raise
                        cycle+=1;next_action=elapsed+args.action_interval
                    if elapsed >= next_sample:
                        item=observe(page,started,cdp)
                        item['storage']=storage_observation(output)
                        item['host_memory']=host_memory_observation()
                        counts=item['metrics']
                        if last_presented != counts['presentedFrames']:
                            last_progress=elapsed;last_presented=counts['presentedFrames']
                        assert elapsed-last_progress < 30,'No completed terminal frame for 30 seconds'
                        assert item['workers']==1,item['workers']
                        assert not item['diagnostics']['suspended'],'Unexpected inactive page'
                        assert item['runtime']['controlErrors']==0,item['runtime']['lastControlError']
                        assert item['runtime']['ledSample']['errors']==0,item['runtime']['ledSample']
                        assert not result['errors'],result['errors']
                        assert not result['external_requests'],result['external_requests']
                        assert not result['crashes']
                        observations.write(json.dumps(item,sort_keys=True)+'\n');observations.flush()
                        result['observations'].append(item)
                        next_sample=elapsed+args.sample_interval
                    if elapsed-last_checkpoint>=60:
                        result['elapsed_seconds']=elapsed;result['cycles']=cycle;save()
                        print(json.dumps({'soak':'running','seconds':round(elapsed),'frames':last_presented,
                            'cycles':cycle,'take_samples':take_info['samples'] if take_info else None}),flush=True)
                        last_checkpoint=elapsed
                    page.wait_for_timeout(1000)
            if page.locator('#pp-stage-exit').is_visible():page.locator('#pp-stage-exit').click()
            page.locator('#pp-sim').click()
            page.locator('#pp-demo').select_option('manual')
            for selector in ('#pp-roll','#pp-pitch','#pp-twist'):page.locator(selector).fill('0')
            page.locator('#pp-center').click()
            page.wait_for_function('Object.values(window.__pocketDiagnostics().motion).every(value=>Math.abs(value)<.01)',timeout=10000)
            before = page.evaluate('window.__plasmaMetrics.presentedFrames')
            page.wait_for_function('(value) => window.__plasmaMetrics.presentedFrames > value + 3',arg=before,timeout=10000)
            result['final_capture']=capture(page)
            frame = result['final_capture']
            assert frame and frame['valid'] == frame['width'] * frame['height'], frame
            assert frame['bytes'] == frame['width'] * frame['height'] * 3
            result['final_observation']=observe(page,started,cdp)
            page.screenshot(path=str(output/'final.png'),full_page=True)
            assert not result['errors'],result['errors']
            assert not result['external_requests'],result['external_requests']
            assert not result['crashes']
            result['elapsed_seconds']=time.monotonic()-started
            result['cycles']=cycle
            result['status']='PASS'
            result['ended_utc']=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())
            result['storage_at_end']=storage_observation(output)
            result['host_memory_at_end']=host_memory_observation()
            if result['observations']:
                memory=[row['memory']['descendant_rss_sum_kib'] for row in result['observations']]
                result['memory_summary']={'first_rss_sum_kib':memory[0],'last_rss_sum_kib':memory[-1],
                    'maximum_rss_sum_kib':max(memory),'median_rss_sum_kib':statistics.median(memory),
                    'interpretation':'Observed process RSS only; shared pages double-counted, no leak-free assertion.'}
            save()
    except Exception as error:
        result['status']='FAIL'
        result['failure']=str(error)
        result['elapsed_seconds']=time.monotonic()-started if started else None
        result['storage_at_end']=storage_observation(output)
        result['host_memory_at_end']=host_memory_observation()
        save()
        raise
    print(json.dumps({key:result.get(key) for key in ('status','source','browser_version','elapsed_seconds','cycles','take','memory_summary')},indent=2))
    return result


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--site',type=Path,required=True)
    cli.add_argument('--output',type=Path,required=True)
    cli.add_argument('--expected-source')
    cli.add_argument('--browser',choices=('chromium','firefox'),default='chromium')
    cli.add_argument('--chromium-channel',choices=('headless-shell','chromium'),default='headless-shell',
                     help='Compare the packaged headless shell with Chromium\'s full-browser headless implementation')
    cli.add_argument('--duration',type=float,default=10800,help='Measured wall seconds after genuine renderer startup')
    cli.add_argument('--record-seconds',type=float,default=600,help='600 exercises the real ten-minute recording limit')
    cli.add_argument('--action-interval',type=float,default=60)
    cli.add_argument('--sample-interval',type=float,default=15)
    args=cli.parse_args()
    if args.browser!='chromium' and args.chromium_channel!='headless-shell':cli.error('--chromium-channel requires Chromium')
    if not math.isfinite(args.duration) or not 5 <= args.record_seconds < args.duration or not 5 <= args.action_interval <= 600 or not 1 <= args.sample_interval <= 60:
        cli.error('Use a finite duration, a take of at least 5 seconds shorter than duration, action interval 5…600, sample interval 1…60')
    run(args)


if __name__=='__main__':main()
