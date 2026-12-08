# PocketPlasma acceptance — evidence ladder

Working status for the December 2026 Studio continuation. The latest completed
[delivery checkpoint](evidence/delivery-2ec9901.json) records all four jobs passing
for source `2ec99010920c6db257e893e8624829d5e71215d0` in
[run 47977095093](https://github.com/techrote/PocketPlasma/actions/runs/47977095093).
It includes the corrected browser smoothing fixture, actual Windows batch entry,
and the generated firmware dependency lock and configuration. The
[preceding checkpoint](evidence/delivery-1aa7a31.json) closed both packaging defects
recorded in the [earlier artifact audit](evidence/checkpoint-eb34e02.json).

The newer source `10047fc8ab0a0740959c7114c492e86620c02747`, including visibility,
focus, protocol, IMU recovery and firmware notice changes, passed the host,
browser and Windows jobs in
[run 47982084424](https://github.com/techrote/PocketPlasma/actions/runs/47982084424).
Firmware compiled and its committed dependency lock remained unchanged, but
notice collection rejected IDF's empty optional component-list entry; no firmware
artifact was uploaded. The collector now records and skips exact empty entries
while still rejecting nonempty relative paths. Replacement artifact qualification
remains pending. Mark a result
PASS only for the source, toolchain and environment that actually executed it.
A newer draft commit does not inherit binary qualification merely because its
tests look similar.

## Evidence available at this checkpoint

| Gate | Executed evidence | Boundary |
|---|---|---|
| Source ownership | Vendor snapshot compared against the inherited source; adapters remain outside `vendor/plasmaterm` | No upstream donor changes |
| Protocol and motion | Node/Python tests; native C parser, IMU and CDC transmitter under address/undefined sanitizers | Synthetic host execution, not board accuracy |
| Simulator | Genuine offline Pyodide/xterm: Chromium 136 smoke/renderer/interaction fixtures at `2ec9901`, plus the frozen `1aa7a31` Chromium 151 rehearsal through all twelve compositions | Headless browser evidence; each execution identifies its own source |
| Studio | Actual browser preset/file round trips, recording/replay/seek/loop, Stage exit and mobile pointer access | Hardware transport doubles are labelled synthetic |
| Bridge | Real loopback WebSocket + pyserial pseudo-terminal, then browser-to-native-C LED frames | No physical COM port or USB device |
| Windows browser package | Run `47977095093`, source `2ec9901`: all 119 corresponding-source files match raw Git blobs; 229-file base inventory, official Python 3.14.10 bytes and isolated wheel imports independently verified. The actual generated `000PLAY.bat` served source-matched health and Studio HTML from a path with spaces and unrelated working directory, then its owned process shut down | Batch-entry evidence proves package startup, not browser or device interaction |
| Firmware compile | Source `2ec9901`: the seven-file artifact inventory and all six declared hashes match, including the actual lock and `sdkconfig`. Source `10047fc`: ESP-IDF 6.1 compiled the newer IMU/configuration and retained the committed lock; subsequent notice collection failed | Unflashed. There is no `10047fc` firmware artifact; original-notice packaging and the resolved console setting require the replacement artifact audit |
| Native ASCIIomium | Same Windows run/source: all three actual CEF/Pyodide/xterm → serialized VT cases passed, including Stage; all nine evidence-file hashes and cleanup results independently verified. CI verified the 487-file complete bundle; this checkpoint's complete bundle was not independently downloaded again | Captured VT uses `--no-terminal`; physical terminal interaction and the CEF device picker remain separate |
| Physical board | No execution in this session | USB enumeration, sensor axes/calibration, matrix order, watchdog timing and thermals remain unqualified |
| Sustained operation | [171.55-second Chromium 151 rehearsal](SUSTAINED_QUALIFICATION.md) passed all twelve modes. Longer Chromium failures and an executor interruption are retained, including a renderer kill during recorded host OOM activity. A separate 2 h 40 min Firefox control is running against frozen source `1aa7a31` | No completed multi-hour or leak-free claim. Host-global OOM counters do not identify the victim or establish an application leak |

The tests and run results are cumulative engineering evidence, not a claim that physical acceptance is complete. Keep the feature PR **Draft/HOLD**; no auto-merge or automated flashing.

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

Compare source-matched ASCIIomium at 80×30, 120×40 and 160×50 with 256/1024/true-colour and 10/15/20 FPS. Record worker production, browser presentation and terminal writes separately. Inspect resize, alpha/popups, keyboard/mouse, letterboxing, CPU/RAM and quit restoration in a real terminal. Automated captured VT and CEF counters cannot establish all operator-visible terminal behaviour.

With explicitly authorised hardware access, preserve the installed firmware/recovery route, then verify device identity and actual enumeration. Confirm six static orientations, signs, centre repeatability, gyro-rate response, BOOT, reconnect and sensor dropout. Check one-pixel/row/column/RGB patterns, host and device caps, and blackout on loss of valid output. Monitor current and temperature; stop on heating, resets or instability. The firmware watchdog is not electrical over-current protection.

Probe the CEF windowless/Alloy chooser with a real device. If unsupported, qualify the explicit loopback bridge from the same packaged source. Touch remains zero until an independently verified driver/electrode implementation exists; GPIO4 is reserved as reference. No unit test establishes absolute heading from the six-axis IMU.
