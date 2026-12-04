"""Build a Windows x64 evaluator from a supplied official Python embeddable ZIP.
The pinned vendor remains in the package; web dependencies still use CDN URLs.
"""
import argparse
import hashlib
import json
import shutil
import tempfile
import zipfile
from pathlib import Path
from tools.prepare import ROOT,stage

def package(embedded,output,source,assets=None):
    embedded=Path(embedded);output=Path(output)
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)/'PocketPlasma';root.mkdir()
        stage(root/'site',assets)
        runtime=root/'runtime';runtime.mkdir()
        with zipfile.ZipFile(embedded) as z:
            for member in z.infolist():
                # Python embeddable distribution is flat; refuse unexpected paths.
                if member.is_dir() or Path(member.filename).name!=member.filename or '/' in member.filename or '\\' in member.filename:
                    raise ValueError('unexpected embedded Python member')
                with z.open(member) as src,(runtime/member.filename).open('wb') as dst:shutil.copyfileobj(src,dst)
        if not (runtime/'python.exe').is_file():raise ValueError('not a Windows embeddable Python distribution')
        shutil.copyfile(ROOT/'tools'/'launch.py',root/'launch.py')
        shutil.copytree(ROOT/'vendor'/'plasmaterm',root/'source'/'vendor'/'plasmaterm')
        shutil.copytree(ROOT/'web'/'pocket',root/'source'/'web'/'pocket')
        shutil.copytree(ROOT/'docs',root/'docs')
        (root/'Launch.cmd').write_text('@echo off\ncd /d "%~dp0"\n"%~dp0runtime\\python.exe" "%~dp0launch.py" --site "%~dp0site" %*\n',encoding='ascii')
        dependencies='Renderer assets are bundled locally.' if assets is not None else 'Internet is required for pinned Pyodide and xterm assets.'
        (root/'START HERE.txt').write_text('Double-click Launch.cmd. Keep its window open. '+dependencies+' Browser simulator needs no board. Optional: Launch.cmd --asciiomium "C:\\path\\asciiomium_live.exe". Not a physical or CEF qualification.\n')
        (root/'BUILD.json').write_text(json.dumps({'source':source,'python_zip_sha256':hashlib.sha256(embedded.read_bytes()).hexdigest(),'local_assets':assets is not None,'physical_tested':False},indent=2)+'\n')
        output.parent.mkdir(parents=True,exist_ok=True)
        with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_DEFLATED) as z:
            for path in sorted(root.rglob('*')):
                if path.is_file():z.write(path,path.relative_to(root.parent).as_posix())
if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--python-zip',required=True,type=Path)
    cli.add_argument('--output',required=True,type=Path)
    cli.add_argument('--source',required=True)
    cli.add_argument('--assets',type=Path)
    args=cli.parse_args()
    package(args.python_zip,args.output,args.source,args.assets)
