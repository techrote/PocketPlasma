"""Acquire the exact versioned renderer assets at package-build time, not at launch."""
import argparse
import hashlib
import json
import shutil
import time
import urllib.request
from pathlib import Path

PY='https://cdn.jsdelivr.net/pyodide/v0.28.2/full/'
XT='https://cdn.jsdelivr.net/npm/@xterm/xterm@6.0.0/'
FIT='https://cdn.jsdelivr.net/npm/@xterm/addon-fit@0.11.0/'
ASSETS={
    **{'pyodide/'+n:PY+n for n in ('pyodide.mjs','pyodide.asm.js','pyodide.asm.wasm','python_stdlib.zip','pyodide-lock.json')},
    'pyodide/LICENSE':'https://raw.githubusercontent.com/pyodide/pyodide/0.28.2/LICENSE',
    'xterm/xterm.mjs':XT+'lib/xterm.mjs',
    'xterm/xterm.css':XT+'css/xterm.css',
    'xterm/LICENSE':XT+'LICENSE',
    'fit/addon-fit.mjs':FIT+'lib/addon-fit.mjs',
    'fit/LICENSE':FIT+'LICENSE',
}
MAX=32*1024*1024

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def acquire(output):
    output=Path(output)
    output.mkdir(parents=True,exist_ok=True)
    manifest={}
    for name,url in ASSETS.items():
        path=output/name;path.parent.mkdir(parents=True,exist_ok=True)
        for attempt in range(3):
            try:
                with urllib.request.urlopen(url,timeout=60) as response:
                    content=response.read(MAX+1)
                if not content or len(content)>MAX:raise ValueError('unexpected asset length')
                path.write_bytes(content)
                break
            except (OSError,ValueError):
                if attempt==2:raise
                time.sleep(1+attempt)
        manifest[name]={'url':url,'sha256':digest(path),'bytes':path.stat().st_size}
    (output/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')

def install(site,assets):
    assets=Path(assets);target=Path(site)/'web'/'assets'
    manifest=json.loads((assets/'MANIFEST.json').read_text(encoding='utf-8'))
    if set(manifest)!=set(ASSETS):raise ValueError('unexpected asset manifest')
    for name,url in ASSETS.items():
        path=assets/name;row=manifest[name]
        if path.is_symlink() or row['url']!=url or path.stat().st_size!=row['bytes'] or digest(path)!=row['sha256']:
            raise ValueError('asset manifest mismatch: '+name)
        dest=target/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,dest)
    shutil.copyfile(assets/'MANIFEST.json',target/'MANIFEST.json')
    web=Path(site)/'web'
    def replace(path,old,new):
        src=path.read_text(encoding='utf-8')
        if src.count(old)!=1:raise ValueError('unexpected vendor dependency: '+old)
        path.write_text(src.replace(old,new),encoding='utf-8')
    replace(web/'plasma-worker.js',PY+'pyodide.mjs','./assets/pyodide/pyodide.mjs')
    replace(web/'plasma-browser.js',XT+'+esm','./assets/xterm/xterm.mjs')
    replace(web/'plasma-browser.js',FIT+'+esm','./assets/fit/addon-fit.mjs')
    replace(web/'index.html',XT+'css/xterm.css','./assets/xterm/xterm.css')
    replace(web/'index.html','  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Orbitron:wght@500;600;700;800&amp;display=swap">','  <!-- Local font fallback for offline operation -->')

if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--output',type=Path,required=True)
    acquire(cli.parse_args().output)
