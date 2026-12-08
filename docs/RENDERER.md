# Renderer and matrix sampling — Studio 003

All changes are PocketPlasma staging adapters. The pinned PlasmaTerm files under
`vendor/plasmaterm` remain unchanged. The twelve compositions retain IDs 0–11;
PlasmaTerm still owns saved configuration, LUT editing, keyboard parameters,
Energy modulation, worker pacing and xterm presentation.

## Visible behavior

Studio Field scale now zooms Original plasma about the field centre as well as
the other compositions. The original field at scale 1 retains the donor's sine
and radial formula and compact ANSI color runs. Custom compositions respond to
the existing X frequency, Y frequency and radius controls through bounded
coordinate scales. Each exponent is limited to ±4; the saved parameter values
are untouched. Motion offsets remain transient.

Composition changes use a 450 ms scalar crossfade. An interrupted transition on
a grid of at most 65,536 cells captures the current scalar mixture and starts
the next fade from it, avoiding the old jump to whichever source had exceeded
half its fade. That captured source remains still until the new fade completes.
Above the cache limit, rapid interruption retains the previous dominant-mode
approximation. Resize discards any snapshot with obsolete dimensions.

Field evaluation dispatches once per frame, precomputes separable trigonometry,
reuses one current geometry cache and compresses repeated ANSI color runs.
Polar/source-distance caches and the single interrupted-fade snapshot are
bounded to 65,536 cells each; changing pose or size replaces obsolete geometry.
Continuously moving poses rebuild the necessary geometry, which is included in
the moving-motion benchmark below.

The first frame after a long browser suspension advances the field and Energy
by at most 250 ms. Hue integrates its current rate, so changing twist does not
multiply a new rate by the entire browser lifetime. A backwards frame time
does not rewind the animation.

## Input and worker boundaries

Both JavaScript boundaries and the Python method validate finite motion,
composition, intensity and scale. Motion magnitude is in [0,1]. The worker owns
one 750 ms motion lease, renewed only after valid motion has been applied; if
the UI stops refreshing, the worker neutralizes its offsets independently.
Browser timer scheduling is not a hardware real-time guarantee.

Explicit Next/Previous LUT and Randomize commands use the donor's command
dispatcher once per request. They work while Studio owns keyboard focus, do
not manufacture held keys, preserve real held keys, and retain LUT persistence,
randomize history and undo behavior. Studio controls suppress the donor's held-key
parameter controls while focused. Clicking back into the terminal restores its
normal keyboard ownership. A primary pointer press on an already-open Keybed
button also transfers focus out of Studio before the donor claims the key;
typing in Studio and secondary or unrelated pointer presses retain their guard.
The [Keybed regression record](evidence/studio-003-keybed-pointer-review.json)
separates deterministic donor-handler tests from actual-browser qualification.
Escape exits Stage through its explicit restore path;
outside Stage, the donor's workspace-reset and palette-editor shortcuts remain.

After worker startup the adapter commits the actual terminal dimensions. This
fixes a reproduced first-load mismatch where xterm was 37×24 while Python still
rendered 36×24, leaving the final capture column blank. The render cursor is
hidden without disabling keyboard input.

## Real terminal sampling

The LED mirror reads xterm's public background-cell API. It handles RGB and
indexed colors, honors hexadecimal theme palette overrides, and reuses xterm's
cell object. Default/blank cells do not establish that a plasma has rendered.
The 8×8 reduction averages stratified samples in linear light, with at most
4×4 source taps per output pixel: 1,024 inspected cells regardless of terminal
size. This reduces single-cell aliasing while keeping the sampling cost bounded.

A completed 8×8 sample is reused during asynchronous terminal writes, rather
than momentarily replacing it with procedural fallback. If no newer complete
sample arrives for 750 ms, it expires. Full PNG capture can await a completed
frame through `bridge.captureAsync(timeoutMs)`; one pending capture is shared
and the timeout is bounded to 100–3,000 ms. The synchronous `capture()` remains
available. Captures are limited to 320×240 sampled cells.

Resize and visibility changes invalidate sampling until a fresh terminal write
completes; a write already in progress at invalidation cannot establish freshness.
Every inspected cell must have an explicit valid background, including every tap of a
filtered matrix sample. This prevents a partially reflowed buffer from being
accepted as a complete capture while the worker commits new geometry.

Completed-write counts and valid cells alone cannot identify the current frame.
An older worker message may arrive after resize, or after a complete hide/show
cycle. Each posted frame therefore carries its grid dimensions and separate
geometry and visibility generations. The browser checks these in the same
message dispatch, before the donor's animation callback can start the write.
It acknowledges and discards obsolete frames; changing back to a previous grid
size cannot make an earlier frame current again. Resize also discards an old
frame already queued for presentation. An in-progress terminal parse is allowed
to finish and acknowledge, but cannot satisfy capture after invalidation.

The worker clears its one pending frame before adopting a new generation, so
obsolete content cannot acquire a fresh stamp when a later acknowledgement
flushes the queue. Geometry requests ignored during Python startup cannot
relabel the first startup-sized frame. These stamps are private adapter metadata;
the donor's ANSI frame format, scheduler and public bridge API are unchanged.

LED smoothing now uses the sRGB transfer function. The host brightness limit
and independent firmware cap are unchanged. None of this establishes physical
matrix orientation, USB enumeration, safe thermals or CEF compatibility.

`window.__pocketPlasmaBridge.diagnostics()` exposes renderer mode/transition,
geometry capacity, completed-frame count, sampled-frame age, sampling errors,
motion expirations and worker control errors for commissioning evidence.
Its retained `lifecycle` state distinguishes `starting`, `ready` and `failed`;
`lifecycle.error` and `fatalError` carry at most 240 characters. A fatal worker
message, uncaught worker error or undecodable worker message clears readiness,
invalidates live samples and resolves a pending capture with null. An explicit
fresh worker-ready event clears the failure. LUT/control errors remain nonfatal.
Terminal-module failures before this adapter loads still use the donor's
visible error status. No failure triggers an automatic reload.
The worker's production-rate measurement starts when its frame loop starts,
after Pyodide initialization. Cold-start loading time is not included in the
first production-rate bucket. The rate of completed terminal writes should be
calculated from completed-frame deltas over elapsed time. It is separate from
worker production, compositor paints and physical terminal output; the donor's
`presentedFrames` counter measures write completion.
Each worker metrics message also includes `metricsWindowMs` (the actual
production interval), `metricsWindowFrames` (frames in that interval), and
`producedFramesTotal` (cumulative successful frame generation). These counters
arrive at the donor's ordinary metrics cadence; UI repaint timing is not their
measurement interval.
`scheduling` records the worker's latest visibility/resize pause acknowledgement:
`visible`, `resizePaused`, `paused` and `producedFramesAtChange`. This last value
is the cumulative generated-frame count at that transition, not a live clock or
an estimate of presented frames.

## Scheduling and bounded work

The retained donor scheduler has one outstanding posted frame and one newest
pending frame. When presentation stops acknowledging frames, newer generation
replaces that pending frame instead of accumulating an application frame queue.
Resize pause discards the pending frame and stops field computation. A late
presentation acknowledgement does not clear that pause; a resize commit does.
The worker-owned motion lease still expires while field generation is paused.

The adapter explicitly pauses worker computation when the document is hidden
or its page lifecycle is inactive. It discards superseded queued frames and
immediately neutralizes transient motion. A hidden page rejects new motion and
live sampling; pending captures resolve with null. Visibility and resize are
independent pause reasons, so a resize commit in a hidden page cannot restart
generation, and showing a page cannot resume an unfinished resize. The donor's
bounded queue, timer yield and renderer remain intact. The motion expiry timer
still runs independently, subject to browser timer throttling.

Returning to a visible page produces current frames without replaying missed
intervals; Python's existing 250 ms integration limit applies. The first metrics
window after recovery may include the paused wall time, which is exposed in
`metricsWindowMs`. A fatal renderer error keeps visibility disabled until an
explicit fresh-ready lifecycle; showing a failed page does not restart it.

`tests/worker_scheduler.test.mjs` executes the actual donor scheduler and staging
hook in a deterministic worker realm. Only its clock and Python boundary are
simulated. It exercises five seconds of missing presentation acknowledgements,
50 pause/commit cycles with late acknowledgements, 50 mixed visibility/resize
cycles, hidden startup, motion expiry during pause and a stopped-loop boundary.
`tests/runtime_visibility.test.mjs` exercises the real browser adapter with a
simulated event/terminal host: pause-before-ack ordering, pending capture
cancellation, stale write completion, page lifecycle and retained fatal state.
`tests/presentation_lifecycle.test.mjs` additionally executes the pinned donor's
actual presentation functions with deterministic message delivery, animation
callbacks and terminal parsing. It covers old frames queued or already writing
at resize, a delayed frame after resize back to the original dimensions, a
posted frame spanning hide/show, and a fatal error during a write. Each recovery
case requires a new frame before capture and live sampling succeed. The unchanged
baseline fails the three queued/posted-frame regressions; the updated adapters
pass all five cases. Exact source/test hashes and host results are retained in
[`renderer-003-presentation-lifecycle.json`](evidence/renderer-003-presentation-lifecycle.json).
These are scheduling invariants, not browser timing or GPU measurements.

The integrated adapter was also checked in genuine offline Pyodide/xterm using
Chrome for Testing 151.0.7922.34 headless shell. Its explicitly synthetic hidden
interval lasted 761.3 ms: the worker acknowledged cumulative frame 748 at both
pause and resume, its motion lease expired while paused, and full 70×32 capture
recovered afterwards. The same run checked complete 42×32 capture after resize
and had zero misses in 100 cached live-matrix reads. Exact source/tree, staged
hashes, driver scope and raw measurements are retained in
[`renderer-003-visibility.json`](evidence/renderer-003-visibility.json). This is
one correctness observation, not sustained-runtime or native CEF qualification.

Frame work remains proportional to the requested terminal grid. The geometry
cache limit controls retained cache allocations; it does not cap field size or
promise a frame-time bound for an arbitrarily large viewport. Julia's per-cell
iteration count is bounded, and spatial control transforms are clamped before
exponentiation. Host renderer tests cover 576 corner combinations of all twelve
compositions, zero/maximum intensity, minimum/maximum scale, extreme finite
spatial inputs and hue rates. A further 120 rapid motion/composition/Energy
changes check finite state, release of obsolete geometry, one-grid transition
snapshots, and byte-unchanged saved configuration. These stated input ranges are
regression coverage, not a physical-device or whole-browser performance claim.

## Matrix orientation and explicit test patterns

`mapMatrixFrame(rgb, layout)` converts the logical 8×8 image into the configured
wire order. `rotation` is clockwise in degrees (0, 90, 180 or 270); `mirrorX` and
`mirrorY` operate on the logical image before rotation. `serpentine` reverses
odd destination rows after rotation. The default is unchanged row-major order.
The transform only permutes complete RGB triplets; it cannot amplify a channel
or alter the protocol's RGB field order. Apply the unchanged `dimRgb` brightness
gate to the mapped frame before transmission.

The logical image and the wire-order preview represent different things. A
serpentine wire-order preview looks reversed on every other row because those
rows are expected to be wired in the opposite physical direction. Only a real
board observation can establish whether a chosen layout is correct.

`commissioningFrame(pattern, index)` returns a fresh, undimmed logical image:

| Pattern | Allowed index | Image |
|---|---|---|
| `off` | 0 | All black |
| `pixel` | 0–63 | One white pixel; logical row-major index |
| `rows` | 0–7 | One white row |
| `columns` | 0–7 | One white column |
| `rgb` | 0–2 | Uniform red, green or blue |
| `checker` | 0–1 | Alternating white/black parity |

Callers must use an explicit, time-bounded test session, retain ordinary stale
device/output gates, and bypass temporal smoothing during patterns so previous
pixels do not leave diagnostic trails. There is no device discovery, automatic
test start or physical acceptance in these pure functions.

## Reproducing the checks

Host regressions:

```sh
node --test tests/*.test.mjs
python -m unittest discover -s tests -v
```

`python tests/browser_renderer.py --site build/site --offline` uses the genuine
staged Pyodide worker and xterm with Playwright/Chromium and serves the localized
site through its own temporary loopback server. It checks focused-button commands, keyboard isolation,
complete-cell capture, cached LED reads during async writes, worker-owned motion
expiry, explicit visibility pause and LED sample expiry after stopping the renderer.
The visibility segment overrides `Document.visibilityState`/`hidden` and dispatches
`visibilitychange`; that driver is synthetic, while worker computation and xterm
remain real. Its transition counters verify that no frames were generated while
paused and that complete capture recovers afterwards. It runs in the browser
qualification gate separately from lightweight host tests, and makes no CEF or
physical-hardware claim.

Compare the previous cumulative source with the current adapter:

```sh
python tests/benchmark_renderer.py --compare f2bf69ccfc2b1287c5b898bd4e1260b17955aa82 --frames 40 --output build/renderer-static.json
python tests/benchmark_renderer.py --compare f2bf69ccfc2b1287c5b898bd4e1260b17955aa82 --moving --frames 40 --output build/renderer-moving.json
```

The benchmark alternates old/new execution order, uses identical palettes,
times and motion, and records thread CPU time separately from elapsed time.
The recorded native CPython run covers 12 modes at 80×30, 120×40 and 160×50,
both at a fixed pose and with a different pose every frame. All 72 cases produce
byte-identical ANSI for every measured/warmup frame at these matched controls.
Median per-mode CPU speedup, grouped by grid size, was 2.46–2.53× at a fixed pose
and 1.81–1.86× with moving poses; individual cases ranged from 1.258× to 3.553×.
These are native render-function measurements on the execution host, not
Pyodide, whole-application, CEF or hardware frame-rate predictions. The exact
hook hashes and individual measurements accompany the evidence JSON files.

The native timing files preserve the bytes actually measured: their candidate
had one additional final LF byte before whitespace cleanup. Appending that byte
to the committed hook reproduces the measured hash exactly; each evidence file
records this mapping and the committed hook hash. No executable text differs.
The real browser comparison in [BROWSER_PERFORMANCE.md](BROWSER_PERFORMANCE.md)
uses the exact committed hook and reports its distinct presentation bottleneck.
