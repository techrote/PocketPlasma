# Local browser runtime investigation

The sustained qualification work observed intermittent Chromium 136 target
crashes in this execution environment. Their cause remains unestablished.
JavaScript errors, worker diagnostics, process memory, browser implementation
and storage availability are separate observations; an absence of one failure
signal does not establish the cause of a different failure.

## Exact runtimes

The initial local tests use Playwright 1.52.0 and its installed Chromium
136.0.7103.25 headless shell. Browser stderr confirms the actual executable
was `chromium_headless_shell-1169`, rather than the full Chromium browser.

The installed primary Playwright 1.62.0 specifies Chrome for Testing
151.0.7922.34, browser revision 1234. Both its full-browser and headless-shell
archives were obtained from Google's official Chrome for Testing object store.
Each download was checked against the object's reported byte length and MD5,
and its independent SHA-256 and executable SHA-256 were recorded. These are
isolated qualification runtimes; production dependencies and launcher behavior
are unchanged.

| Runtime | Official archive bytes | Archive SHA-256 | Observation |
|---|---:|---|---|
| CFT 151 full browser | 193,282,658 | `ae8736ac28bc69278551500f219fc749575648263c43ec5990749eff43b9fcf8` | Version command works; browser launch aborts before navigation |
| CFT 151 headless shell | 120,231,126 | `3cfc2bd00d1bafcf8a68dc74c9c92bb7150ddc8d26ade948a776316e1cec4f14` | Exact matching runtime retained for subsequent sustained qualification |

URLs, object integrity checks, executable hashes and the local runtime identity
are recorded in
[`evidence/runtime-003-chromium151-full.json`](evidence/runtime-003-chromium151-full.json)
and
[`evidence/runtime-003-chromium151-shell.json`](evidence/runtime-003-chromium151-shell.json).

[Playwright's browser documentation](https://playwright.dev/python/docs/browsers#chromium-new-headless-mode)
distinguishes its ordinary headless shell from the full browser selected by
`channel='chromium'`. A runtime comparison must record both the browser version
and implementation. Playwright's default arguments can also differ between
versions; retained stderr captures the complete launch command.

## Full-browser startup restriction

Full CFT 151 aborts in this host's process-singleton initialization because
creation of its socket is denied (`Operation not permitted`). The failure is
reported at `process_singleton_posix.cc:297` with SIGABRT, before any page or
PocketPlasma code loads. The launch result and stderr are preserved alongside
the runtime evidence. This establishes that this full-browser invocation is
unavailable in the execution environment. It does not explain the earlier
136 headless-shell target crashes.

The blocked full-browser binary and both reproducible download archives were
removed after their hashes were captured to preserve workspace space. Only the
matching modern headless-shell runtime was retained. No host restriction was
disabled or bypassed, and no product launch flags were changed.

## Storage observation and capture verification

The workspace reached zero available bytes while the two new runtime archives
and extracted full browser were present. Shell extraction failed with ENOSPC.
Removing only these owned, reproducible temporary artifacts restored space,
after which the modern shell was extracted successfully. No storage samples
exist for the earlier target crashes, so this later event is not assigned as
their cause. Subsequent sustained runs record shared storage availability.

The full CFT 151 attempt could not qualify application behavior. The corrected
capture regression was therefore completed on the installed 136 headless shell:
70×32 capture had all 2,240 cells; synchronous capture was unavailable at an
actual resize boundary; asynchronous capture recovered all 1,344 cells of the
42×32 resized field; live matrix sampling had zero misses after restoration.
Worker motion expiry and stopped-renderer sample expiry also passed, with zero
worker control errors. The staged files were independently reproduced from
application commit `4fedd73b9ff143d2e0b4c87ca8a9ffe273279621` and all recorded
hashes matched. The browser test harness is identified separately in
[`evidence/renderer-003-resize-capture.json`](evidence/renderer-003-resize-capture.json).

This document records the investigation and its limits. A sustained pass must
come from an actually completed run with its own source, duration, browser and
resource evidence; downloading a newer executable is not such a pass.
