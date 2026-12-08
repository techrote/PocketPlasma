# Matched-source browser renderer measurements

This optional campaign measures the actual Pyodide → ANSI → xterm pipeline
with local, verified dependencies in Linux headless Chromium 136.0.7103.25.
It compares cumulative baseline `f2bf69ccfc2b1287c5b898bd4e1260b17955aa82`
with published Studio checkpoint `eb34e02d0b7933eb79e2cf6541ba9f05f4333c00`.
The full source identities, hook hashes, asset manifest, measurement adapter,
configuration, individual samples and resource observations are in
[`evidence/renderer-003-browser.json`](evidence/renderer-003-browser.json).

The [current-source correspondence](evidence/renderer-003-current-source-correspondence.json)
independently verifies that the complete staged Python renderer and locked
asset manifest at `1dbfe122` are byte-identical to that measured candidate.
The worker/browser adapters have since gained lifecycle and capture fixes.
The measurements below therefore retain their original source and environment;
they are not a newly measured current-pipeline or Firefox speedup.

## What was held constant

Both exact revisions were archived into temporary directories and staged with
the same local dependencies. The test verifies emitted frame dimensions,
uses the same 12 compositions, neutral motion, font size 12, viewport 1280×900,
60 FPS target, and configuration (X frequency .35, Y frequency .45, radius .6,
speed .6, hue shift .6). It hides controls and freezes external controller
inputs through an identical measurement adapter. The real terminal writes,
worker messages, field computation and matrix sampling remain active.

Each pair alternates execution order. Both pages use the same browser process;
the inactive worker is paused. Each mode/size gets 2 seconds to settle before
a 1.5 second sample. Three exact grids and all 12 modes produce 36 paired cases.
The pages retain independent animation and hue clocks across alternating
samples. Their phases can differ even when geometry and controls match, adding
variation to field cost and terminal output. The fixed-time native ANSI-parity
checks are separate evidence.
This is a short diagnostic comparison, not a statistically powered benchmark.
No production source or pinned vendor file is modified by the harness.

## Results and their meaning

The table reports medians across the 12 modes for each grid. Compute speedup
is the median of the paired ratios, rather than the ratio of column medians.

| Grid | Worker compute, baseline → Studio | Paired compute speedup | Terminal write completions/s, baseline → Studio | Write latency p95, baseline → Studio |
|---|---:|---:|---:|---:|
| 80×30 | 7.20 → 3.76 ms | 1.80× | 18.92 → 18.83 | 43.8 → 44.1 ms |
| 120×40 | 12.03 → 5.84 ms | 1.78× | 10.50 → 10.58 | 64.8 → 61.6 ms |
| 160×50 | 19.54 → 9.59 ms | 2.01× | 6.70 → 6.67 | 86.1 → 88.7 ms |

The optimized fields reduce computation, but that improvement does not produce
a material median terminal throughput gain in this environment. At 160×50,
the worker's median reported generation rate rises from 41.88 to 58.23 FPS
while terminal completion remains about 6.7/s. This is consistent with the
main-thread presentation path limiting throughput at these sizes.

Composition is also relevant. Julia has broad, flat color areas and far fewer
DOM nodes than fields with many color runs. At 160×50 its measured worker
compute is 28.71 → 20.82 ms, yet terminal completions are 31.00 → 36.20/s.
Most denser fields complete about 6–8 terminal writes/s at the same size.
CDP reports substantial main-thread task, layout and style work. Together these
observations motivate a controlled alternative xterm renderer experiment;
they do not establish that a particular renderer will be faster everywhere.

All cases remain in the evidence, including the 80×30 mode 4 sample whose
compute time increased (5.66 → 6.52 ms). Individual paired compute ratios range
from 0.87× to 3.56×. The short samples and shared execution host allow timing
noise. The median p95 values above are descriptive, with few observations in
the slowest cases; they are not tail-latency guarantees.

The donor's `presentedFrames` counter increments after `terminal.write`
completion. It does **not** count compositor paints or physical display
refreshes. Worker production, terminal parse completion and visible rendering
are separate measurements. CDP snapshots bracket the sample with additional
control-call overhead, so their task deltas are not exact sample utilization.
These results make no Windows, CEF, GPU, physical board or thermal claim.

## Resource-pressure observation

An earlier run used a larger 2200×1200 viewport while other browser jobs were
active and ended with a crashed Chromium target after four completed pairs.
Its partial observations are preserved in
[`evidence/renderer-003-browser-incomplete.json`](evidence/renderer-003-browser-incomplete.json).
The cause was not established; it is not attributed to application memory
growth or an out-of-memory event. The complete run used the smaller common
viewport, exclusive browser scheduling and per-pair process/resource snapshots.
It finished all 36 pairs without a target crash. Those changes do not isolate
a single causal explanation for the earlier interruption.

## Reproduce explicitly

The optional harness needs Playwright/Chromium and previously acquired local
assets. It serves both temporary sites itself and blocks external requests.
It does not add another CI job or use the network to fetch dependencies.

```sh
python tests/benchmark_browser_renderer.py \
  --baseline f2bf69ccfc2b1287c5b898bd4e1260b17955aa82 \
  --candidate eb34e02d0b7933eb79e2cf6541ba9f05f4333c00 \
  --assets build/assets --warmup-ms 2000 --sample-ms 1500 \
  --output build/browser-renderer-comparison.json
```

Use `--grids` and `--modes` for a narrower hypothesis-driven comparison. The
harness writes each completed pair immediately, preserving useful evidence
if a later case is interrupted. Resource snapshots are best effort; unavailable
process counters are recorded as unavailable instead of being treated as zero.
