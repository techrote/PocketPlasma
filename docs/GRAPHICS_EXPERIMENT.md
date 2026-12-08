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
The workspace is refitted after a completed switch because DOM and WebGL round
cell widths differently. Explicit Stage grid dimensions remain donor-owned.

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

## Measured result: retain the DOM default

The nine paired cases in
[`evidence/graphics-003-swiftshader.json`](evidence/graphics-003-swiftshader.json)
use identical application source `eb34e02d0b7933eb79e2cf6541ba9f05f4333c00`,
configuration, font and viewport on both sides. They alternate execution order,
pause the inactive worker, and use the same 2-second warmup/1.5-second sample
windows as the earlier browser campaign. The adapter and addon hashes identify
the exact measured experimental source.

Chromium 136's ordinary headless launch selected ANGLE/SwiftShader software
WebGL2. The experiment did not add a GPU-enabling launch switch. In this
environment the addon reduced terminal throughput in every measured pair:

| Grid | Composition | DOM write completions/s | WebGL write completions/s |
|---|---|---:|---:|
| 80×30 | Original plasma | 23.18 | 10.46 |
| 80×30 | Julia orbit | 59.83 | 35.86 |
| 80×30 | Woven turbulence | 24.40 | 14.09 |
| 120×40 | Original plasma | 13.62 | 7.97 |
| 120×40 | Julia orbit | 53.61 | 21.06 |
| 120×40 | Woven turbulence | 12.94 | 8.22 |
| 160×50 | Original plasma | 6.91 | 4.33 |
| 160×50 | Julia orbit | 45.46 | 13.38 |
| 160×50 | Woven turbulence | 6.60 | 4.38 |

WebGL achieves 0.29–0.66× the DOM completion rate in these short observations.
Animation-callback intervals also worsen in the denser cases. This is software
renderer evidence and does not predict hardware GPU performance. It provides
no basis for enabling this addon in ordinary staging, the production asset lock
or the packaged application. The optional source remains available for a future
controlled hardware experiment; no additional native CEF job was added for it.

The initial actual-browser lifecycle regression passed activation, explicit DOM
restoration, real context-loss fallback, blocked-module fallback, denied-context
fallback, complete captures and live matrix sampling. Its exact adapter hashes
are preserved in
[`evidence/graphics-003-initial-fallback.json`](evidence/graphics-003-initial-fallback.json).
Screenshot review then found that switching renderers changed the cell width.
Adding workspace refit exposed a separate production capture bug: the old
sampler accepted 915 valid cells from a 59×30 buffer while xterm reflowed it.
That failing observation is preserved in
[`evidence/graphics-003-resize-reproduction.json`](evidence/graphics-003-resize-reproduction.json).

The production correction rejects every incomplete set of inspected cells and
requires a new terminal write after resize. The ordinary DOM renderer regression
now checks the actual geometry-change boundary: synchronous capture is null,
then asynchronous capture recovers all 1,344 cells of a 42×32 field and restores
live sampling without misses. Its exact staged application and harness hashes
are in
[`evidence/renderer-003-resize-capture.json`](evidence/renderer-003-resize-capture.json).
The paired performance result predates the workspace refit and capture fix;
it is not relabelled as a measurement of the later source.

## Scope and promotion gate

Chromium observations are not native CEF or physical GPU qualification. The
pinned native donor has prior basic WebGL1 readback evidence, while this addon
requires WebGL2. The earlier check does not establish that this xterm addon,
its context-loss fallback, or its performance
works through the Windows CEF offscreen host. No production-default change is
justified until addon-level native execution and the fallback paths have been
observed. Hardware WebSerial, board axes, LED orientation and thermals remain
independent manual gates.
