# Sustained browser qualification

This optional campaign exercises the ordinary offline application through a
real browser. It records wall time, source and asset hashes, completed terminal
frames, recording/replay behaviour, resize and Stage transitions, complete-cell
captures, bounded matrix tests and process observations. It is separate from
the short default host and CI checks.

## Current campaign

The three-hour campaign is in progress. The frozen application is published
source `1aa7a31a1e34e13786d8ce2b5236dd6acf6ea811`, tree
`4877042b8c9094934ce4fdba9f279770de57f33f`, with verified local runtime assets.
The engine is Chromium headless shell **151.0.7922.34**, driven by Playwright
1.62.0. [Browser runtime provenance](BROWSER_RUNTIME.md) records the official
download identities and the full-browser startup restriction in this host.
This is neither native CEF nor physical device qualification.

The campaign starts by recording ten real minutes of simulated orbit motion.
It then repeatedly imports and replays that exported take at all four supported
rates, seeks and loops, visits all twelve compositions, changes field controls,
resizes through desktop and mobile geometries, enters and exits Stage, and
waits for actual five-second matrix test expiry. Every exercise cycle requires
a complete xterm background capture. A final return to neutral simulator input
and screenshot completes the fixture.

Application source is frozen independently of ongoing development. The
measurement harness also records its own SHA-256. A later measurement-only
revision adds host-visible memory and shared filesystem observations; those
values must not be interpreted as memory owned only by PocketPlasma. Brief
correctness tests in other processes may overlap this campaign, so its frame
counts are observations, not a controlled performance comparison.

## Rehearsals and interruptions

All attempts remain visible in the evidence record:

| Attempt | Executed outcome | Interpretation |
|---|---|---|
| Chromium 136, source `1c134d3` | Failed after 32.74 s with an unsupported fractional playback rate | Reproduced UI value mismatch; fixed and covered by actual replay controls |
| Chromium 136, source `79bd11f` | Target process crashed after 138.47 s, with no page exception | Cause is unestablished; no process stderr or storage samples were available for that attempt |
| Chromium 151, source `1aa7a31` | **PASS, 171.55 s**; all twelve modes, fifteen exercise cycles, five resizes, four matrix expiries, three Stage entries and four take imports | A short rehearsal only; no multi-hour claim |
| First three-hour attempt, same application source | Executor interruption after the last observation at 30.38 s | The command session and tool runtime state disappeared; no application failure or completed run was recorded |

The passing newer-engine rehearsal includes additional application fixes, so
it does not isolate the engine as the cause of the older target crash. A later
shared-filesystem capacity event and the full Chromium singleton-socket
restriction are separately observed host conditions, not explanations of that
earlier crash. The interrupted attempt is not counted as a pass or added to the
elapsed time of its restart.

The restart began at **2026-12-08 03:06 UTC**. Its final outcome and measured
elapsed time will replace this in-progress status after execution completes.

## Reproduce the optional fixture

Install Playwright and a matching browser in the intended environment, acquire
the pinned application assets, then use a clean checkout:

```sh
python tools/prepare.py --assets build/assets
python tests/browser_soak.py --site build/site \
  --output build/evidence/sustained-browser \
  --expected-source "$(git rev-parse HEAD)" \
  --duration 10800 --record-seconds 600 \
  --action-interval 60 --sample-interval 15
```

For a short rehearsal, use `--duration 170 --record-seconds 10
--action-interval 10 --sample-interval 5`. `--browser firefox` selects the
installed Firefox runtime. `--chromium-channel chromium` explicitly selects
the full Chromium headless implementation instead of the default headless
shell. Record the actual version; the implementations are distinct.

Set `DEBUG=pw:browser` and redirect stderr to a file when investigating a process
crash. Preserve `result.json`, the flushed `observations.jsonl`, exported take,
process log and final screenshot. The fixture checkpoints every minute. A
`running` file left behind by a lost execution environment is incomplete, not
a pass; retain the original record and add an interruption note separately.

## Interpretation limits

Terminal counters measure completed xterm writes, not compositor refresh or
physical terminal presentation. The RSS sum includes the Playwright driver
and shared pages and can double-count physical memory. Chromium page heap
counters exclude the Pyodide worker. Host-visible memory and filesystem space
also reflect unrelated activity. These observations can expose a failure or
growth pattern, but cannot establish that the application is leak-free.

No connected board, actual serial chooser, Windows terminal input, thermal
behaviour or electrical safety is exercised. Those remain the separate gates
in [ACCEPTANCE.md](ACCEPTANCE.md).
