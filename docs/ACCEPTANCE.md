# PocketPlasma acceptance — evidence ladder

Working status for the December 2026 Studio continuation. The most recent fully audited
[delivery checkpoint](evidence/delivery-d10d508.json) is source
`d10d5089ce5b3454c8b717ebd2fc03e8b698437c`, tree
`d2bd80247ebb9a6b41953b72c9bbd7a7bc90a634`, in
[run 47996447416](https://github.com/techrote/PocketPlasma/actions/runs/47996447416).
Host, browser and Windows jobs passed, including **107 Node and 71 Python tests**,
actual Windows batch entry, and all three native CEF cases. Both evaluator ZIPs
were independently downloaded and verified against their manifests, raw Git
source and runtime/dependency pins.

This checkpoint includes Stage Escape state retention, full-library deleted-preset
recovery, delayed import ownership, inactive-page replay protection and observed
stale-library conflict recovery. It also fixes repeated/global cancellation that
could release a serial-port owner before its I/O thread finished; the
[ownership record](evidence/bridge-003-owned-cancellation.json) retains the
baseline failure, bounded regressions and independent shutdown observations.
Export statuses describe a request and require confirmation of the completed file.

The unchanged firmware job was skipped. Its last independently audited build is
source `6c424f306d777c68e419e4a53e9f08b5b73efe14` in
[run 47982727164](https://github.com/techrote/PocketPlasma/actions/runs/47982727164),
with its own [artifact identity, dependency lock, resolved USB console settings
and original notice inventory](evidence/delivery-6c424f3.json).
Earlier packaging failures and repairs remain in the
[initial artifact audit](evidence/checkpoint-eb34e02.json) and
[replacement audit](evidence/delivery-1aa7a31.json); the separate
[firmware notice-collection failure](evidence/delivery-10047fc.json) is retained too.
A result applies only to the source, toolchain, environment and case that ran.
Later commits do not relabel the audited binary packages. Final targeted review
reproduced additional named-preset import, Keybed pointer-focus and native watcher
startup ownership defects. Their narrow corrections have focused regression
evidence and require a new combined workflow and package audit. The downloads
below retain their original `d10d508` identity and do not contain those corrections.

Some host observations retain their original local worktree commit identifiers.
The [source correspondence record](evidence/source-correspondence-003.json)
maps them to published commits only when the complete Git trees are identical.
Unmapped local revisions retain their original file hashes and limited evidence
scope; another published revision is not silently substituted for them.

## Audited Windows downloads

These packages belong to the audited `d10d508` source above. GitHub downloads an
outer artifact ZIP containing the evaluator ZIP and its `.sha256` sidecar.
Extract that wrapper, then extract the entire evaluator ZIP. The checksums below
identify the inner evaluator ZIPs; the audit also records the different outer
GitHub digests.

| Evaluator | Download | Inner evaluator SHA256 |
|---|---|---|
| Ordinary-browser package | [Windows browser evaluator](https://github.com/techrote/PocketPlasma/actions/runs/47996447416/artifacts/16139153573) | `a4ec6c9072ce591b9a0e36be252785557609eae0eb8e652bd48c92d5e955f957` |
| Browser plus unchanged native host | [Complete ASCIIomium evaluator](https://github.com/techrote/PocketPlasma/actions/runs/47996447416/artifacts/16138959520) | `f0caa2fc343a408112f3e2f2863eeaf49952aa65b482573e2a2f457baf9aab6a` |

Run `Verify.cmd`, then `000PLAY.bat` for the ordinary browser. The complete
package also has `Launch-ASCIIomium.cmd`; see [Quickstart](QUICKSTART.md) for
Stage, native download opt-in, file-import restrictions and shutdown controls.
Actions artifacts are temporary downloads, not permanent releases.

## Evidence available at this checkpoint

| Gate | Executed evidence | Boundary |
|---|---|---|
| Source ownership | Vendor snapshot compared against the inherited source; adapters remain outside `vendor/plasmaterm` | No upstream donor changes |
| Protocol and motion | Node/Python tests; native C parser, IMU and CDC transmitter under address/undefined sanitizers | Synthetic host execution, not board accuracy |
| Simulator | Genuine offline Pyodide/xterm: Chromium 136 smoke/renderer/interaction fixtures at `d10d508`, plus the frozen `1aa7a31` Chromium 151 rehearsal through all twelve compositions | Headless browser evidence; each execution identifies its own source |
| Studio | Actual browser preset/file round trips, recording/replay/seek/loop, Stage exit, mobile pointer access, and sequential stale-library recovery with a real same-origin storage peer | Hardware/lifecycle drivers are labelled synthetic; the library comparison/write pair is not atomic |
| Bridge ownership | Real loopback WebSocket + pyserial pseudo-terminal, then browser-to-native-C LED frames. Five focused ownership regressions cover repeated/global cancellation, first-cancellation propagation, context/result handling and normal completion inside a handled caller exception | No physical COM port or USB device. Focused cancellation proofs are separate from the reconnect campaign |
| Bridge sustained reconnects | The [independently reconciled final campaign](evidence/bridge-reconnect-d10d508.json), on clean frozen `d10d508`, passed **900.23 seconds / 898 cycles**, with 770 byte-exact LED forwarding checks and 128 directly observed blocked writes. Every completed cycle returned to 11 descriptors and two tasks; cached executor workers were idle, all shut down at the end, and no unhandled event-loop error was recorded. Original result, journal, context and console are archived with hashes | One TCP abort per blocked-write cycle; repeated/global task cancellation has separate focused proofs. Resource samples do not establish leak freedom. The [earlier 900.27-second run](evidence/bridge-reconnect-10047fc.json) retains its original `10047fc` source; durations are not combined |
| Windows browser package | Run `47996447416`, source `d10d508`: all 178 source files match raw Git blobs. The 336-file base inventory, 36 official Python 3.14.10 files, 11 locked renderer assets and locked bridge wheels/notices are independently verified. Actual Windows isolated imports and generated `000PLAY.bat` entry passed from a path with spaces and unrelated working directory, with source-matched HTTP health/HTML and owned cleanup | Batch-entry evidence proves package startup, not browser or device interaction |
| Firmware compile | Run `47982727164`, source `6c424f3`: exact 60-file artifact inventory and all 59 declared hashes verified. The committed component lock is byte-identical; `sdkconfig` confirms UART0 primary and no secondary USB Serial/JTAG console. The notice index accounts for 52 original files from the selected SDK and all three managed components. Firmware source, notice collector and workflow are unchanged at `d10d508` | Unflashed. Compilation, configuration and notice custody do not establish physical USB or board behavior |
| Native ASCIIomium | Windows run `47996447416`, source `d10d508`: all three actual CEF/Pyodide/xterm → serialized VT cases passed, including Stage; all nine evidence-file hashes and cleanup results independently verified. The downloaded 594-file complete bundle contains the exact 256-file pinned donor and all 178 corresponding-source files | Captured VT uses `--no-terminal`; physical terminal interaction and the CEF device picker remain separate. The pinned host deliberately disables local file pickers |
| Physical board | No execution in this session | USB enumeration, sensor axes/calibration, matrix order, watchdog timing and thermals remain unqualified |
| Sustained operation | [171.55-second Chromium 151 rehearsal](SUSTAINED_QUALIFICATION.md) passed all twelve modes. Longer Chromium failures and an executor interruption are retained. The Firefox control on frozen `1aa7a31` failed after 2,769.29 s and 35 cycles. The newer frozen `1dbfe122` trial failed after 1,051.50 s and seven cycles; both retain content-process signal 9 reports and host-global OOM-counter observations | No completed multi-hour or leak-free claim. Host-global OOM counters do not identify their victims or establish an application leak; later source changes need separate checks |

The tests and run results are cumulative engineering evidence, not a claim that physical acceptance is complete. Keep the feature PR **Draft/HOLD**; no auto-merge or automated flashing.

## Open project milestones

The existing project issues retain their separate operator acceptance work.
This mapping identifies which software evidence supports each milestone; it
does not close those issues or turn host results into physical observations.

| Project milestone | Software evidence available here | Remaining operator work |
|---|---|---|
| [#1 — Portable visual instrument](https://github.com/techrote/PocketPlasma/issues/1) | Genuine offline PlasmaTerm/Pyodide/xterm, transient controls, complete-cell sampling, Stage/recovery, and actual CEF serialized VT | Interactive Windows Terminal presentation, pointer/keyboard behavior and actual terminal restoration |
| [#2 — WebSerial and explicit bridge](https://github.com/techrote/PocketPlasma/issues/2) | Bounded protocol/session tests, actual localhost WebSocket/pyserial PTYs, browser-to-C packet path, and persistent reconnect evidence | Explicit device selection in a real browser and CEF, real USB/COM reconnects and native bridge operation with the board |
| [#3 — Independent matrix firmware](https://github.com/techrote/PocketPlasma/issues/3) | ESP-IDF target compilation, dependency/configuration/notice custody, parser/TX sanitizer tests and independent gravity-filter comparisons | Authorized installation/recovery, enumeration, axes/signs, pixel order, current/temperature and measured watchdog behavior; touch remains unimplemented |
| [#4 — Visual quality and portable delivery](https://github.com/techrote/PocketPlasma/issues/4) | Source-exact offline Windows packages, unchanged native donor, three captured native cases, descriptive paired browser measurements and preserved failed sustained trials | Real terminal visual/readability comparison across the requested combinations and measured end-to-end input/device latency; no completed multi-hour pass |

## Repeatable software checks

The [README](../README.md) has host commands. Additional optional integration fixtures are:

```sh
python tests/bridge_loopback.py --output build/bridge-result.json
python tests/browser_smoke.py --site build/site --offline --output build/browser-result.json
python tests/browser_renderer.py --site build/site --offline --output build/browser-renderer-result.json
python tests/browser_interaction.py --site build/site --output build/browser-interaction-result.json
python tests/browser_bridge.py --site build/site --output build/browser-bridge-result.json
```

Browser fixtures require Playwright and a real installed browser, plus staged local assets; bridge fixtures require pyserial and websockets. Each fixture owns its local server and closes it. They block external asset requests and inspect real Pyodide/xterm output. The bridge fixture compiles the actual C parser/transmitter and uses a POSIX pseudo-terminal. `browser_interaction.py` explicitly substitutes WebSerial objects to test races; it cannot establish native device permission.

The bounded workflow keeps host, browser, Windows packaging and a changed-firmware build within the existing qualification workflow. It does not provision GPU/hardware farms or chain validation workflows. Host checks remain the quick default. Actual CEF execution and source/package verification are performed on Windows, not inferred from headless Chromium.

## Native and physical acceptance still required

Use the blank [operator acceptance record](OPERATOR_ACCEPTANCE.md) to retain
source/package identity, observations, failures and unrun checks separately for
each actual browser, native terminal and board session.

Compare source-matched ASCIIomium at 80×30, 120×40 and 160×50 with 256/1024/true-colour and 10/15/20 FPS. Record worker production, browser presentation and terminal writes separately. Inspect resize, alpha/popups, keyboard/mouse, letterboxing, CPU/RAM and quit restoration in a real terminal. Automated captured VT and CEF counters cannot establish all operator-visible terminal behaviour.

With explicitly authorised hardware access, preserve the installed firmware/recovery route, then verify device identity and actual enumeration. Confirm six static orientations, signs, centre repeatability, gyro-rate response, BOOT, reconnect and sensor dropout. Check one-pixel/row/column/RGB patterns, host and device caps, and blackout on loss of valid output. Monitor current and temperature; stop on heating, resets or instability. The firmware watchdog is not electrical over-current protection.

Probe the CEF windowless/Alloy chooser with a real device. If unsupported, qualify the explicit loopback bridge from the same packaged source. Touch remains zero until an independently verified driver/electrode implementation exists; GPIO4 is reserved as reference. No unit test establishes absolute heading from the six-axis IMU.
