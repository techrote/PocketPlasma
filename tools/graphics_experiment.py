#!/usr/bin/env python3
"""Add the explicit WebGL experiment to an existing, localized staged site.

Ordinary prepare.py and production dependency locks are intentionally unchanged.
The optional addon must be acquired separately from the pinned official package.
"""
import argparse
import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = {
    'addon-webgl.mjs': '5ac2cbbb8a861ba99176eda0ee91f10c08de32d091e3488edf699ad111131ebb',
    'LICENSE': '21b975c39532001d431dc3b2c29fbff691d83f370833a66b54698bda290fde0e',
}


def install(site, assets):
    site, assets = Path(site).resolve(), Path(assets).resolve()
    metadata = json.loads((site / 'POCKETPLASMA_PROVENANCE.json').read_text(encoding='utf-8'))
    if metadata.get('schema') != 'pocketplasma-stage-v1' or not metadata.get('local_assets'):
        raise ValueError('the experiment requires an existing asset-localized PocketPlasma stage')
    browser = site / 'web/plasma-browser.js'
    contents = browser.read_text(encoding='utf-8')
    if 'POCKETPLASMA_STAGE_V1' not in contents or 'POCKETPLASMA_WEBGL_EXPERIMENT_V1' in contents:
        raise ValueError('expected an ordinary PocketPlasma stage without an existing graphics experiment')
    for name, expected in ASSETS.items():
        actual = hashlib.sha256((assets / name).read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError(f'WebGL experiment asset integrity mismatch: {name}')
    experiment = ROOT / 'web/pocket/experimental-webgl'
    destination = site / 'web/pocket-graphics'
    destination.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(experiment / 'graphics.mjs', destination / 'graphics.mjs')
    target_assets = site / 'web/assets/webgl'
    target_assets.mkdir(parents=True, exist_ok=True)
    for name in ASSETS:
        shutil.copyfile(assets / name, target_assets / name)
    hook = (experiment / 'runtime-hook.js').read_text(encoding='utf-8')
    browser.write_text(contents + '\n' + hook, encoding='utf-8')
    result = {'schema': 'pocketplasma-graphics-experiment-v1', 'production_default': False,
        'xterm_version': '6.0.0', 'webgl_addon_version': '0.19.0',
        'source': 'https://github.com/xtermjs/xterm.js/tree/6.0.0/addons/addon-webgl',
        'asset_sha256': ASSETS,
        'module_sha256': hashlib.sha256((experiment / 'graphics.mjs').read_bytes()).hexdigest(),
        'runtime_hook_sha256': hashlib.sha256(hook.encode()).hexdigest()}
    (site / 'GRAPHICS_EXPERIMENT.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--site', type=Path, required=True)
    parser.add_argument('--webgl-assets', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(install(args.site, args.webgl_assets), indent=2))
