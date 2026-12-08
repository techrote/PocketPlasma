# PocketPlasma acceptance — evidence ladder

Working status for the December 2026 Studio continuation. The latest completed
[delivery checkpoint](evidence/delivery-1dbfe12.json) records the host, browser
and Windows jobs passing for source
`1dbfe1227050ce257372f68c60fd864aed14b333` in
[run 47988140403](https://github.com/techrote/PocketPlasma/actions/runs/47988140403).
It includes actual Windows batch entry, source-exact browser and native-host
packages, Stage Escape state retention, full-library deleted-preset recovery,
and delayed import ownership/inactive-page replay regressions. All 100 Node and
66 Python tests passed. The browser verified that the newer take remains
exportable and an inactive import stays paused until explicit Play.
The unchanged firmware job was skipped. Its latest
[four-job checkpoint](evidence/delivery-6c424f3.json), source
`6c424f306d777c68e419e4a53e9f08b5b73efe14` in
[run 47982727164](https://github.com/techrote/PocketPlasma/actions/runs/47982727164),
retains its own artifact identity and independently verified dependency lock,
resolved USB console configuration and original SDK/component notice inventory. The
[preceding checkpoint](evidence/delivery-1aa7a31.json) closed both packaging defects
recorded in the [earlier artifact audit](evidence/checkpoint-eb34e02.json).

The preceding source `10047fc8ab0a0740959c7114c492e86620c02747`, including visibility,
focus, protocol, IMU recovery and firmware notice changes, passed the host,
browser and Windows jobs in
[run 47982084424](https://github.com/techrote/PocketPlasma/actions/runs/47982084424).
Firmware compiled and its committed dependency lock remained unchanged, but
notice collection rejected IDF's empty optional component-list entry; no firmware
artifact was uploaded. The corrected collector records and skips exact empty
entries while still rejecting nonempty relative paths. The replacement artifact
has now passed independent inspection; the earlier failure remains recorded in
[its source-specific audit](evidence/delivery-10047fc.json). Mark a result
PASS only for the source, toolchain and environment that actually executed it.
A newer draft commit does not inherit binary qualification merely because its
tests look similar.

Some host observations retain their original local worktree commit identifiers.
The [source correspondence record](evidence/source-correspondence-003.json)
maps them to published commits only when the complete Git trees are identical.
Unmapped local revisions retain their original file hashes and limited evidence
scope; another published revision is not silently substituted for them.

## Evidence available at this checkpoint

| Gate | Executed evidence | Boundary |
|---|---|---|
| Source ownership | Vendor snapshot compared against the inherited source; adapters remain outside `vendor/plasmaterm` | No upstream donor changes |
| Protocol and motion | Node/Python tests; native C parser, IMU and CDC transmitter under address/undefined sanitizers | Synthetic host execution, not board accuracy |
| Simulator | Genuine offline Pyodide/xterm: Chromium 136 smoke/renderer/interaction fixtures at `1dbfe122`, plus the frozen `1aa7a31` Chromium 151 rehearsal through all twelve compositions | Headless browser evidence; each execution identifies its own source |
| Studio | Actual browser preset/file round trips, recording/replay/seek/loop, Stage exit and mobile pointer access | Hardware transport doubles are labelled synthetic |
| Bridge | Real loopback WebSocket + pyserial pseudo-terminal, then browser-to-native-C LED frames. A separate [900.27-second persistent campaign](evidence/bridge-reconnect-10047fc.json) on `10047fc` completed 898 connection cycles, 770 byte-exact round trips and 128 directly observed blocked-write cancellations; every cycle returned to 13 descriptors and 2 tasks, with cached executor workers idle | No physical COM port or USB device. The production bridge and loopback fixture bytes also match `4a75134`; this does not relabel the original run source |
| Windows browser package | Run `47988140403`, source `1dbfe122`: all 165 corresponding-source files match raw Git blobs; the 311-file base inventory, official Python 3.14.10 bytes and locked wheel bytes are independently verified. Isolated wheel imports passed in the actual Windows CI job. The generated `000PLAY.bat` served source-matched health and Studio HTML from a path with spaces and unrelated working directory, then its owned process shut down | Batch-entry evidence proves package startup, not browser or device interaction |
| Firmware compile | Run `47982727164`, source `6c424f3`: exact 60-file artifact inventory and all 59 declared hashes verified. The committed component lock is byte-identical; `sdkconfig` confirms UART0 primary and no secondary USB Serial/JTAG console. The notice index accounts for 52 original files from the selected SDK and all three managed components. Firmware source, notice collector and workflow are unchanged at `1dbfe122` | Unflashed. Compilation, configuration and notice custody do not establish physical USB or board behavior |
| Native ASCIIomium | Windows run `47988140403`, source `1dbfe122`: all three actual CEF/Pyodide/xterm → serialized VT cases passed, including Stage; all nine evidence-file hashes and cleanup results independently verified. CI verified the 569-file complete bundle; this checkpoint's complete bundle was not independently downloaded again | Captured VT uses `--no-terminal`; physical terminal interaction and the CEF device picker remain separate |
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
