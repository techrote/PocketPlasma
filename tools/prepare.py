#!/usr/bin/env python3
"""Stage the pinned PlasmaTerm snapshot with non-destructive PocketPlasma overlays."""
import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
UPSTREAM=ROOT/'vendor'/'plasmaterm'
REQUIRED=('LICENSE','plasma.py','plasma_config_gen.py','web/index.html',
          'web/plasma-browser.js','web/plasma-worker.js','web/plasma-lut-editor.mjs')
PIN='dfad2ddbdaa62438194a771ad4086ed1c2cfbff0'

def integration_provenance():
    """Record this checkout honestly; an archive is identified by its packager.

    A parent checkout must not be mistaken for the copied application's source.
    Dirty stages retain the base commit and an explicit dirty flag; only the
    immutable Git-blob export promises a source-exact deliverable.
    """
    def git(*args):
        return subprocess.check_output(['git','-C',str(ROOT),*args],
            text=True,stderr=subprocess.DEVNULL,timeout=3).strip()
    try:
        if Path(git('rev-parse','--show-toplevel')).resolve()!=ROOT.resolve():return {}
        return {'integration_sha':git('rev-parse','HEAD'),
                'integration_tree':git('rev-parse','HEAD^{tree}'),
                'integration_dirty':bool(git('status','--porcelain','--untracked-files=normal'))}
    except (OSError,subprocess.SubprocessError):return {}

def _check_destination(dest):
    dest=Path(dest)
    if dest.exists() and not dest.is_dir():raise ValueError('staging destination must be a directory')
    resolved=dest.resolve()
    protected=(ROOT.resolve(),*(ROOT/name for name in ('vendor','web','tools','firmware','tests','docs','.git','.github')))
    protected=tuple(path.resolve() for path in protected)
    if any(resolved==p or resolved in p.parents for p in protected) or any(p in resolved.parents for p in protected[1:]):
        raise ValueError('unsafe staging destination')
    if dest.is_symlink():raise ValueError('staging destination must not be a symlink')
    if dest.exists():
        try:marker=json.loads((dest/'POCKETPLASMA_PROVENANCE.json').read_text(encoding='utf-8'))
        except (OSError,ValueError):raise ValueError('refusing to replace an unmarked directory')
        if not isinstance(marker,dict) or marker.get('schema')!='pocketplasma-stage-v1' or marker.get('source')!='techrote/PlasmaTerm':
            raise ValueError('refusing to replace an unmarked directory')

def stage(dest,assets=None):
    """Build a replacement completely before removing the last usable site.

    Missing or corrupt offline assets used to leave a half-staged, unmarked site
    that could not be retried without manually deleting it. Both the replacement
    and the rollback live beside the destination, on the same filesystem.
    """
    dest=Path(dest)
    _check_destination(dest)
    for name in REQUIRED:
        if not (UPSTREAM/name).is_file():
            raise FileNotFoundError(UPSTREAM/name)
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.'+dest.name+'-stage-',dir=dest.parent) as tmp:
        replacement=Path(tmp)/'site'
        metadata=_build(replacement,assets)
        _check_destination(dest)
        previous=Path(tmp)/'previous'
        if dest.exists():dest.rename(previous)
        try:replacement.rename(dest)
        except OSError:
            if previous.exists():previous.rename(dest)
            raise
    return metadata

def _build(dest,assets):
    shutil.copytree(UPSTREAM,dest)
    pocket=ROOT/'web'/'pocket'
    target=dest/'web'/'pocket'
    target.mkdir(parents=True,exist_ok=True)
    for item in pocket.glob('*'):
        if item.suffix in ('.mjs','.css'):
            shutil.copyfile(item,target/item.name)

    for path,overlay in (('web/plasma-browser.js','runtime-hook.js'),
                         ('web/plasma-worker.js','worker-hook.js')):
        output=dest/path
        original=output.read_text(encoding='utf-8')
        if 'POCKETPLASMA_STAGE_V1' in original:
            raise ValueError('vendor unexpectedly contains prior stage marker')
        output.write_text(original+'\n/* POCKETPLASMA_STAGE_V1 */\n'+
                          (pocket/overlay).read_text(encoding='utf-8')+'\n',encoding='utf-8')

    output=dest/'plasma.py'
    output.write_text(output.read_text(encoding='utf-8')+'\n# POCKETPLASMA_STAGE_V1\n'+
                      (pocket/'python-hook.py').read_text(encoding='utf-8')+'\n',encoding='utf-8')

    html=dest/'web'/'index.html'
    page=html.read_text(encoding='utf-8')
    if page.count('</head>')!=1 or page.count('</body>')!=1 or 'pocket/controller.mjs' in page:
        raise ValueError('upstream HTML layout changed; staging needs review')
    page=page.replace('</head>','<link rel="stylesheet" href="./pocket/controller.css">\n</head>')
    page=page.replace('</body>','<script type="module" src="./pocket/controller.mjs"></script>\n</body>')
    html.write_text(page,encoding='utf-8')
    if assets is not None:
        try:from tools.local_assets import install
        except ModuleNotFoundError:from local_assets import install
        install(dest,assets)
    metadata={'schema':'pocketplasma-stage-v1','source':'techrote/PlasmaTerm','sha':PIN,
              'license':'AGPL-3.0','physical_tested':False,'local_assets':assets is not None}
    metadata.update(integration_provenance())
    (dest/'POCKETPLASMA_PROVENANCE.json').write_text(json.dumps(metadata,indent=2)+'\n')
    return metadata

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'build'/'site')
    parser.add_argument('--assets',type=Path,help='Verified locally acquired renderer assets')
    args=parser.parse_args()
    stage(args.output,args.assets)
    print('Staged source-exact web renderer + PocketPlasma adapters in',args.output)
    command=[sys.executable,str(ROOT/'tools'/'launch.py'),'--site',str(args.output.resolve())]
    if os.name=='nt':
        print('Launch (PowerShell): & '+' '.join("'"+value.replace("'","''")+"'" for value in command))
    else:
        print('Launch (POSIX shell):',shlex.join(command))
    print('Add --asciiomium PATH to select an existing terminal host.')
