"""Bounded Windows CEF/VT qualification of the packaged, unchanged web app.

A same-origin fixture observes the real app in a full-viewport iframe. It never
replaces the renderer, grants device permission, or claims physical terminal I/O.
"""
import argparse
import functools
import hashlib
import io
import json
import os
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.launch import SiteHandler, create_server
from tools.verify_package import verify

PROBE = r'''<!doctype html><meta charset="utf-8"><title>PocketPlasma CEF qualification</title>
<style>html,body{margin:0;width:100%;height:100%;overflow:hidden}iframe{position:fixed;inset:0;width:100%;height:100%;border:0}</style>
<iframe id="app" src="/web/" title="Unchanged PocketPlasma application"></iframe>
<script>
const params=new URL(location.href).searchParams,token=params.get('token'), started=performance.now();
const observed={schema:'pocketplasma-cef-app-v1',success:false,errors:[],captures:[],motion_seen:false,composition_seen:false,recenter_seen:false,stage_requested:params.get('stage')==='1',stage_visible:false};
let done=false,phase=0,phaseFrame=0,hooked=false;
async function finish(failure){
 if(done)return;done=true;
 observed.failure=failure||null;observed.success=!failure;observed.elapsed_ms=performance.now()-started;
 try{await fetch('/__pocketplasma__/observation?token='+token,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(observed)});}catch{}
}
function setControl(w,id,value,type='input'){
 const element=w.document.getElementById(id);if(!element)throw Error('missing control '+id);
 element.value=value;element.dispatchEvent(new w.Event(type,{bubbles:true}));
}
const interval=setInterval(()=>{
 if(done){clearInterval(interval);return;}
 if(performance.now()-started>45000){finish('app probe timed out');return;}
 try{
  const w=document.getElementById('app').contentWindow;
  if(!hooked&&w.document.readyState==='complete'){
   hooked=true;w.addEventListener('error',e=>observed.errors.push(String(e.message).slice(0,200)));
  }
  const d=w.__pocketDiagnostics?.(),m=w.__plasmaMetrics;
  if(!d?.plasmaReady||!m||m.presentedFrames<3)return;
  observed.stage_visible=w.document.getElementById('pp-stage-exit')?.hidden===false;
  if(observed.stage_requested&&!observed.stage_visible)return;
  const capture=w.__pocketPlasmaBridge?.capture();if(!capture)return;
  let hash=2166136261,lit=0;
  for(const value of capture.rgb){hash=Math.imul(hash^value,16777619);if(value)lit++;}
  const sample={frame:m.presentedFrames,width:capture.width,height:capture.height,hash:hash>>>0,lit};
  if(!lit)return;
  if(observed.captures.length<12&&(!observed.captures.length||observed.captures.at(-1).hash!==sample.hash))observed.captures.push(sample);
  if(phase===0){setControl(w,'pp-roll','35');phase=1;phaseFrame=m.presentedFrames;return;}
  if(phase===1&&d.motion.x>.5&&m.presentedFrames>phaseFrame+2){
   observed.motion_seen=true;setControl(w,'pp-composition','3','change');phase=2;phaseFrame=m.presentedFrames;return;
  }
  if(phase===2&&d.composition===3&&m.presentedFrames>phaseFrame+6){
   observed.composition_seen=true;w.document.getElementById('pp-center').click();phase=3;phaseFrame=m.presentedFrames;return;
  }
  if(phase===3&&Math.abs(d.motion.x)<.02&&m.presentedFrames>phaseFrame+3&&observed.captures.length>=3){
   observed.recenter_seen=true;observed.diagnostics=d;observed.metrics=m;finish(observed.errors.length?'page error':null);
  }
 }catch(error){finish(String(error.message||error).slice(0,300));}
},75);
</script>'''


class ProbeHandler(SiteHandler):
    def send_head(self):
        parsed = urlsplit(self.path)
        if parsed.path == '/__pocketplasma__/probe':
            token = parse_qs(parsed.query).get('token', [''])[0]
            if token != self.server.probe_token:
                self.send_error(403)
                return None
            document = PROBE
            if parse_qs(parsed.query).get('stage', ['0'])[0] == '1':
                document = document.replace('src="/web/"', 'src="/web/?stage=1"')
            body = document.encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            return io.BytesIO(body)
        return super().send_head()

    def do_POST(self):
        parsed = urlsplit(self.path)
        token = parse_qs(parsed.query).get('token', [''])[0]
        origin = f'http://127.0.0.1:{self.server.server_port}'
        if (parsed.path != '/__pocketplasma__/observation' or token != self.server.probe_token
                or self.headers.get('Origin') != origin):
            self.send_error(403)
            return
        try:
            size = int(self.headers.get('Content-Length', '-1'))
            if not 0 < size <= 32768:
                raise ValueError('invalid observation length')
            observation = json.loads(self.rfile.read(size))
            if not isinstance(observation, dict) or observation.get('schema') != 'pocketplasma-cef-app-v1':
                raise ValueError('invalid observation schema')
        except (ValueError, OSError):
            self.send_error(400)
            return
        with self.server.probe_lock:
            if self.server.probe_result is None:
                self.server.probe_result = observation
        self.send_response(204)
        self.send_header('Content-Length', '0')
        self.end_headers()


def recorded(command, cwd, timeout, record):
    started = time.monotonic()
    try:
        process = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=timeout, encoding='utf-8', errors='replace')
        record.update(returncode=process.returncode, stdout=process.stdout[-16384:], stderr=process.stderr[-16384:])
        return process
    except subprocess.TimeoutExpired as error:
        record['timed_out'] = True
        for key in ('stdout', 'stderr'):
            value = getattr(error, key) or ''
            record[key] = (value.decode('utf-8', errors='replace') if isinstance(value, bytes) else value)[-16384:]
        raise
    finally:
        record['elapsed_seconds'] = time.monotonic() - started


def run(package, output):
    if os.name != 'nt':
        raise ValueError('native CEF execution requires a Windows runner; no simulated pass is available')
    package = Path(package).resolve()
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    before = verify(package)
    build = json.loads((package / 'BUILD.json').read_text(encoding='utf-8'))
    donor = build.get('asciiomium')
    if not donor or not before['local_assets']:
        raise ValueError('native smoke requires the optional donor and bundled offline assets')
    summary = {
        'schema': 'pocketplasma-asciiomium-qualification-v1',
        'source': build['source'], 'asciiomium_source': donor['source_revision'],
        'physical_windows_terminal': False, 'physical_device': False, 'cef_device_picker': False,
        'probe': 'same-origin full-viewport iframe of the unchanged staged app',
        'success': False, 'cases': [],
    }
    server = create_server(package / 'site', 0)
    server.RequestHandlerClass = functools.partial(ProbeHandler, directory=str(package / 'site'))
    server.probe_lock = threading.Lock()
    server.probe_result = None
    server.probe_token = secrets.token_hex(16)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    executable = package / 'asciiomium' / 'asciiomium_live.exe'
    try:
        with tempfile.TemporaryDirectory(prefix='pocket-cef-outside-') as tmp:
            version = summary['version_process'] = {}
            process = recorded([str(executable), '--version'], tmp, 20, version)
            if process.returncode or donor['source_revision'] not in process.stdout or 'CEF ABI/header match: yes' not in process.stdout:
                raise ValueError('native donor version/source/ABI check failed')
            for colors, fps, columns, rows, stage in [('256', 10, 80, 30, False), ('1024', 15, 120, 40, True), ('true', 20, 160, 50, False)]:
                label = f'{colors}-{fps}fps-{columns}x{rows}' + ('-stage' if stage else '')
                record = {'case': label, 'colors': colors, 'terminal_fps_cap': fps, 'columns': columns, 'rows': rows, 'stage': stage}
                summary['cases'].append(record)
                with server.probe_lock:
                    server.probe_token = secrets.token_hex(16)
                    server.probe_result = None
                url = f'http://127.0.0.1:{server.server_port}/__pocketplasma__/probe?token={server.probe_token}'
                if stage:
                    url += '&stage=1'
                report = output / (label + '.json')
                svg = output / (label + '.svg')
                vt = output / (label + '.vt')
                command = [str(executable), '--private', '--url', url, '--no-terminal', '--quiet',
                           '--width', '1280', '--height', '800', '--fps', str(fps), '--cef-fps', '30',
                           '--colors', colors, '--columns', str(columns), '--rows', str(rows),
                           '--duration-ms', '18000', '--report', str(report), '--evidence-svg', str(svg), '--vt-output', str(vt)]
                process_record = record['process'] = {}
                process = recorded(command, tmp, 50, process_record)
                if report.is_file():
                    record['native'] = json.loads(report.read_text(encoding='utf-8'))
                with server.probe_lock:
                    record['application'] = server.probe_result
                if process.returncode:
                    raise ValueError('native CEF process failed: ' + label)
                native = record.get('native', {})
                observation = record['application']
                if not observation or observation.get('success') is not True:
                    raise ValueError('real PlasmaTerm app probe failed: ' + label)
                if observation.get('stage_visible') is not stage:
                    raise ValueError('native Stage entry did not match the requested presentation: ' + label)
                if not (native.get('load', {}).get('complete') and native['load']['http_status'] == 200
                        and native.get('runtime', {}).get('closed_cleanly')
                        and native.get('browser', {}).get('profile_cleanup')
                        and native.get('scheduler', {}).get('rendered_frames', 0) >= 10
                        and native.get('source', {}).get('view_paint_count', 0) >= 10):
                    raise ValueError('native rendering/load/cleanup evidence failed: ' + label)
                for path in (report, svg, vt):
                    if not path.is_file() or path.stat().st_size == 0:
                        raise ValueError('native evidence missing: ' + path.name)
                record['evidence_sha256'] = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in (report, svg, vt)}
            if verify(package) != before:
                raise ValueError('package inventory changed during native smoke')
            summary['success'] = True
            summary['package_unchanged'] = True
    except Exception as error:
        summary['failure'] = {'type': type(error).__name__, 'message': str(error)}
        raise
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
        (output / 'RESULT.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    return summary


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--package', type=Path, required=True)
    cli.add_argument('--output', type=Path, required=True)
    args = cli.parse_args()
    result = run(args.package, args.output)
    print(json.dumps({'success': result['success'], 'source': result['source'], 'asciiomium_source': result['asciiomium_source'], 'cases': len(result['cases'])}))


if __name__ == '__main__':
    main()
