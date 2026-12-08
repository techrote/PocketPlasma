# Sustained browser qualification

This optional campaign exercises the ordinary offline application through a
real browser. It records wall time, source and asset hashes, completed terminal
frames, recording/replay behaviour, resize and Stage transitions, complete-cell
captures, bounded matrix tests and process observations. It is separate from
the short default host and CI checks.

## Completed campaign outcomes

**No completed multi-hour pass has been established.** The latest Firefox
trial requested **90 minutes** on published source
`1dbfe1227050ce257372f68c60fd864aed14b333`, tree
`ab6c1282479fb35db5407d55c751248ad291d6ae`, and **failed after 1,051.50 seconds
(17 min 31.5 s)**. The earlier engine control requested **2 hours 40 minutes**
on source `1aa7a31a1e34e13786d8ce2b5236dd6acf6ea811`, tree
`4877042b8c9094934ce4fdba9f279770de57f33f`, and **failed after 2,769.29 seconds
(46 min 9 s)**. Both used **Firefox 137.0** with Playwright 1.52.0 and frozen,
independently verified application assets. The newer trial includes the later
frame-generation, Stage Escape, deleted-preset recovery and recording-import
fixes; it does not qualify subsequent changes.

[Browser runtime provenance](BROWSER_RUNTIME.md) records the preceding
Chromium download identities and full-browser startup restriction. This is
neither native CEF nor physical device qualification. Repeated process
terminations and uncontrolled shared-host resource pressure ended further
long browser retries during this session.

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
values must not be interpreted as memory owned only by PocketPlasma. A browser
startup overlapped one Chromium trial; the following Chromium retry and both
Firefox trials reserved the local PocketPlasma browser window exclusively.
Other activity on this shared host remains uncontrolled. Frame counts are
observations, not a controlled performance comparison.

Each trial retains its own source identity. Later changes require their own
exact-source host/browser checks; an earlier campaign does not retroactively
qualify them.

## Rehearsals and interruptions

All attempts remain visible in the evidence record:

| Attempt | Executed outcome | Interpretation |
|---|---|---|
| Chromium 136, source `1c134d3` | Failed after 32.74 s with an unsupported fractional playback rate | Reproduced UI value mismatch; fixed and covered by actual replay controls |
| Chromium 136, source `79bd11f` | Target process crashed after 138.47 s, with no page exception | Cause is unestablished; no process stderr or storage samples were available for that attempt |
| Chromium 151, source `1aa7a31` | **PASS, 171.55 s**; all twelve modes, fifteen exercise cycles, five viewport-set requests, four matrix expiries, three Stage entries and four take imports | A short rehearsal only; no multi-hour claim |
| First three-hour attempt, same application source | Executor interruption after the last observation at 30.38 s | The command session and tool runtime state disappeared; no application failure or completed run was recorded |
| Chromium 151 restart, same source | Failed after 743.96 s; completed the real ten-minute take and two exercise cycles before a page crash | A Chromium 136 startup began about four seconds before the failure; no preceding fatal/OOM stack diagnostic established the cause |
| Exclusive Chromium 151 retry, identical staged bytes | Failed after 226.87 s during initial recording, before replay | CDP reported `killed`, code `9`; host-global OOM kills rose from 16 to 18 during the final 15.33 s observation interval |
| Exclusive Firefox 137 control, identical staged bytes | Failed after 2,769.29 s, 35 exercise cycles, all twelve modes and a complete ten-minute take | Firefox logged its content process exiting on signal 9; host-global OOM kills rose from 24 to 30 in the final 14.49 s observation interval |
| Exclusive Firefox 137 trial, newer source `1dbfe122` | Failed after 1,051.50 s, seven exercise cycles covering modes 0–6, and a complete ten-minute take | Firefox logged content PID 157 exiting on signal 9. The host-global OOM counter was 30 at start, 31 while the app continued, 31 at the last healthy observation, and 32 after failure |

The passing newer-engine rehearsal includes additional application fixes, so
it does not isolate the engine as the cause of the older target crash. A later
shared-filesystem capacity event and the full Chromium singleton-socket
restriction are separately observed host conditions, not explanations of that
earlier crash. The interrupted attempt is not counted as a pass or added to the
elapsed time of its restart.

The 743.96-second trial exported **13,006 samples**, lasting **599,948.9 ms**
and occupying **1,994,064 bytes**, with its initial mapper state intact. The
exclusive retry's last sampled descendant RSS was about 717 MiB, below its
earlier peak, while shared available memory fluctuated substantially. The
recorded kill during OOM activity supports a resource-pressure explanation;
the host-global counter cannot identify victims or prove an application leak,
and the unsampled tail cannot exclude a brief allocation burst.

Independent reviews retain the relevant samples and exact evidence identities:
[replay-trial review](evidence/renderer-003-sustained-independent-review.json),
[exclusive-kill review](evidence/renderer-003-sustained-exclusive-review.json)
and [Firefox control review](evidence/firefox-control-independent-review.json),
plus the [newer-source Firefox review](evidence/renderer-003-current-firefox-failure-review.json).
The [archive index](evidence/sustained-003-archive-index.json) identifies original
result files, full ten-minute takes, journals and process logs preserved as gzip files.

The Firefox control began at **2026-12-08 03:33 UTC** and its content process
was reported killed at **04:20:10 UTC**. Its 182 observations include 61,898
completed terminal writes at the last sample, one worker, and no recorded
application, control or sampling errors. All 35 cycle captures were complete;
the run exercised nine take imports, twelve viewport-set requests (eleven size
changes), seven Stage entries and nine matrix expirations. Its exported take has 10,943 samples over
599,984 ms and occupies 1,573,385 bytes.

At the last sample, summed descendant RSS was 953,256 KiB, below the earlier
1,393,892 KiB peak; the subsequently killed content process accounted for
350,040 KiB. Shared available memory was variable. The content-process signal
and host OOM activity are concrete observations, but the host counter does not
identify its victims and the unsampled final interval cannot exclude a short
allocation burst. There is no final neutral-recovery capture or sustained PASS.
No external application requests were observed; Firefox's own update/settings
services are outside that page-routing observation. Failed and interrupted
attempts are never added together to claim a longer continuous run.

The newer-source trial began at **2026-12-08 04:39 UTC**; Firefox reported its
content process exiting on signal 9 at **04:56:47 UTC**. Its 69 observations
match the flushed journal. At the last successful observation, 1,034.64 seconds
into measurement, the page had completed 21,061 terminal writes, retained one
worker, and reported no application, control or sampling errors. All seven
exercise captures were complete. Two imports, two Stage entries and two matrix
expirations completed; only modes 0–6 were visited, and the mobile viewport was
not reached. The valid take contains 11,007 samples over 599,996 ms, occupies
1,582,504 bytes and includes its initial mapper state. The automatic ten-minute
recording limit was exercised.

The newer trial's last descendant RSS sum was 1,115,508 KiB, below its sampled
peak of 1,488,256 KiB. Its host OOM counter first rose from 30 to 31 by the
1,003.57-second observation while the application continued, then rose from 31
at the last healthy sample to 32 after failure. The final 16.85 seconds measure
the gap from the last successful page observation to the recorded harness
failure; they do not independently timestamp the kill. There is no final
neutral capture, observation or screenshot. The signal and counter changes
are recorded facts, with no identified victim in the host counter, established
cause of termination, or application-leak or leak-free conclusion.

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
Choose a fresh output directory for each attempt: the fixture refuses to
overwrite an existing result, journal, take or final screenshot. A PASS also
requires a complete final capture after the return to neutral simulator input.

## Interpretation limits

Terminal counters measure completed xterm writes, not compositor refresh or
physical terminal presentation. The RSS sum includes the Playwright driver
and shared pages and can double-count physical memory. Chromium page heap
counters exclude the Pyodide worker. Chromium's browser-level
[`Target.targetCrashed`](https://chromedevtools.github.io/devtools-protocol/tot/Target/#event-targetCrashed)
event retains raw termination status/code; it is unavailable in Firefox.
Host-visible memory, kernel OOM-kill counts and filesystem space also reflect
unrelated activity. These observations can expose a failure or
growth pattern, but cannot establish that the application is leak-free.

No connected board, actual serial chooser, Windows terminal input, thermal
behaviour or electrical safety is exercised. Those remain the separate gates
in [ACCEPTANCE.md](ACCEPTANCE.md).
