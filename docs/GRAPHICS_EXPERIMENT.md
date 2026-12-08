# Optional xterm WebGL experiment

This experiment addresses the measured DOM presentation cost described in
[BROWSER_PERFORMANCE.md](BROWSER_PERFORMANCE.md). It keeps the actual Python
field generator, worker pacing, ANSI stream, xterm buffer, LUT controls, matrix
sampling and capture path. Only xterm's presentation renderer changes.

Ordinary `tools/prepare.py`, the production dependency lock, portable package
and application default remain unchanged. The experimental adapter lives under
`web/pocket/experimental-webgl`; ordinary staging does not copy that directory.
The installer must be invoked explicitly on a separate, already localized
stage. Even that experimental stage starts with the DOM renderer unless its
page URL includes `?graphics=webgl`.

## Pinned dependency and lifecycle

The experiment uses official `@xterm/addon-webgl` version 0.19.0, the version
declared by xterm.js tag 6.0.0, under its MIT license. The installer verifies the
exact addon module and license SHA-256 values before copying them. It does not
download assets or modify the production asset manifest. Source and asset
identities are recorded in the experimental site's `GRAPHICS_EXPERIMENT.json`.

Integration uses the public `terminal.loadAddon()`, `addon.onContextLoss` and
`addon.dispose()` APIs. The official addon's disposal restores xterm's original
renderer; this adapter does not access terminal internals. A failed module
import, unavailable WebGL2 context, or context-loss notification restores DOM
rendering. The official addon gives a lost context three seconds to recover
before notifying its consumer. There is no automatic retry loop; selecting
WebGL again is an explicit request.

A generation counter prevents a delayed module import from re-enabling WebGL
after DOM was selected. Only one addon instance and one context-loss listener
are retained. `window.__pocketGraphics.status()` reports the requested and
active renderer, pending state, context-loss/fallback counts and a bounded error
message. `select('dom')` and `select('webgl')` return the resulting status.

Primary source references:

- [Version and package metadata](https://github.com/xtermjs/xterm.js/blob/6.0.0/addons/addon-webgl/package.json)
- [Public addon activation and disposal](https://github.com/xtermjs/xterm.js/blob/6.0.0/addons/addon-webgl/src/WebglAddon.ts)
- [WebGL2 initialization and context-loss timing](https://github.com/xtermjs/xterm.js/blob/6.0.0/addons/addon-webgl/src/WebglRenderer.ts)

## Run the separate experiment

Acquire and verify the optional addon from its exact official package first.
`--webgl-assets` points to a directory containing `addon-webgl.mjs` and `LICENSE`;
the required hashes are embedded in the explicit experiment installer.

```sh
mkdir -p build/assets-experimental/webgl
curl --fail --location 'https://cdn.jsdelivr.net/npm/@xterm/addon-webgl@0.19.0/lib/addon-webgl.mjs' --output build/assets-experimental/webgl/addon-webgl.mjs
curl --fail --location 'https://cdn.jsdelivr.net/npm/@xterm/addon-webgl@0.19.0/LICENSE' --output build/assets-experimental/webgl/LICENSE
```

The recorded acquisition independently matched these two files against the
published npm tarball and verified its SHA-512 integrity. The experiment
installer repeats exact file-hash checks before allowing use.

```sh
python tools/prepare.py --output build/graphics-site --assets build/assets
python tools/graphics_experiment.py --site build/graphics-site --webgl-assets build/assets-experimental/webgl
node --test experiments/webgl/graphics.test.mjs
python experiments/webgl/browser_graphics.py --site build/graphics-site \
  --output build/graphics-regression.json --screenshots build/graphics-screenshots
```

The real-browser fixture verifies activation, full-cell buffer capture, live
matrix sampling, explicit restoration of DOM, a real `WEBGL_lose_context`
extension event, and continued frames after fallback. Separate fixtures abort
the addon module request and deny WebGL context creation. They do not change
product launch flags. Screenshots preserve the actual field before and after
context loss. The test records the browser-reported renderer, including a
software renderer when that is what the environment provides.

For a controlled comparison, use the same source revision on both sides:

```sh
python tests/benchmark_browser_renderer.py --baseline HEAD --candidate HEAD \
  --assets build/assets --webgl-assets build/assets-experimental/webgl \
  --graphics-before dom --graphics-after webgl --modes 0,5,8 \
  --warmup-ms 2000 --sample-ms 1500 --output build/graphics-comparison.json
```

Both staged pages receive the identical experimental adapter; only their
explicit renderer selection differs. The harness rejects an unavailable or
changed backend instead of silently recording DOM fallback as WebGL. It
records terminal-write completions, xterm render events, animation-callback
intervals and CDP counters separately. None is called a compositor paint rate.

## Scope and promotion gate

Chromium observations are not native CEF or physical GPU qualification. The
pinned native donor has prior basic WebGL1 readback evidence, while this addon
requires WebGL2. The earlier check does not establish that this xterm addon,
its context-loss fallback, or its performance
works through the Windows CEF offscreen host. No production-default change is
justified until addon-level native execution and the fallback paths have been
observed. Hardware WebSerial, board axes, LED orientation and thermals remain
independent manual gates.
