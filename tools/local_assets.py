"""Acquire the exact versioned renderer assets at package-build time, not at launch."""
import argparse
import hashlib
import json
import os
import shutil
import tempfile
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
LOCK_PATH=Path(__file__).with_name('assets.lock.json')

def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()

def locked_assets():
    lock=json.loads(LOCK_PATH.read_text(encoding='utf-8'))
    rows=lock.get('assets',{})
    if lock.get('schema')!='pocketplasma-assets-v1' or set(rows)!=set(ASSETS):
        raise ValueError('invalid renderer asset lock')
    for name,url in ASSETS.items():
        row=rows[name]
        if (row.get('url')!=url or type(row.get('bytes')) is not int or
                not 0<row['bytes']<=MAX or not isinstance(row.get('sha256'),str) or
                len(row['sha256'])!=64 or any(c not in '0123456789abcdef' for c in row['sha256'])):
            raise ValueError('invalid renderer asset lock: '+name)
    return rows

def _matches(path,row):
    return (path.is_file() and not path.is_symlink() and
            path.stat().st_size==row['bytes'] and digest(path)==row['sha256'])

def verify(assets):
    """Authenticate cached assets against the committed lock, never a new download."""
    assets=Path(assets)
    expected=locked_assets()
    manifest=json.loads((assets/'MANIFEST.json').read_text(encoding='utf-8'))
    if manifest!=expected:raise ValueError('asset manifest differs from the committed lock')
    for name,row in expected.items():
        path=assets/name
        if any(p.is_symlink() for p in (assets,path.parent,path)) or not _matches(path,row):
            raise ValueError('asset content mismatch: '+name)
    return expected

def acquire(output):
    output=Path(output)
    output.mkdir(parents=True,exist_ok=True)
    manifest=locked_assets()
    for name,row in manifest.items():
        url=row['url']
        path=output/name;path.parent.mkdir(parents=True,exist_ok=True)
        if output.is_symlink() or path.parent.is_symlink():raise ValueError('asset directories must not be symlinks')
        if _matches(path,row):
            print('Cached:',name,flush=True)
            continue
        for attempt in range(3):
            try:
                with urllib.request.urlopen(url,timeout=30) as response:
                    content=response.read(row['bytes']+1)
                if len(content)!=row['bytes'] or hashlib.sha256(content).hexdigest()!=row['sha256']:
                    raise ValueError('download differs from the committed asset lock: '+name)
                with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
                    tmp.write(content)
                try:os.replace(tmp.name,path)
                finally:Path(tmp.name).unlink(missing_ok=True)
                print('Verified:',name,flush=True)
                break
            except (OSError,ValueError):
                if attempt==2:raise
                time.sleep(1+attempt)
    (output/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')

def install(site,assets):
    assets=Path(assets);target=Path(site)/'web'/'assets'
    manifest=verify(assets)
    for name,url in ASSETS.items():
        path=assets/name;row=manifest[name]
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
    cli.add_argument('--verify',action='store_true',help='Verify a cached asset directory without network access')
    args=cli.parse_args()
    if args.verify:
        verify(args.output)
        print('All renderer assets match the committed lock.')
    else:acquire(args.output)
