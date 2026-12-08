# PocketPlasma acceptance — evidence ladder

Working status for the December 2026 Studio continuation. The [replacement delivery checkpoint](evidence/delivery-1aa7a31.json) independently verifies actual artifacts for source `1aa7a31a1e34e13786d8ce2b5236dd6acf6ea811`; it closes both packaging defects recorded at the [earlier checkpoint](evidence/checkpoint-eb34e02.json). Its host, Windows and firmware jobs passed, while one browser fixture failed on a single-sample smoothing assumption; the fixture correction is awaiting the next hosted run. Mark a result PASS only for the source, toolchain and environment that actually executed it. A newer draft commit does not inherit binary qualification merely because its tests look similar.

## Evidence available at this checkpoint

| Gate | Executed evidence | Boundary |
|---|---|---|
| Source ownership | Vendor snapshot compared against the inherited source; adapters remain outside `vendor/plasmaterm` | No upstream donor changes |
| Protocol and motion | Node/Python tests; native C parser, IMU and CDC transmitter under address/undefined sanitizers | Synthetic host execution, not board accuracy |
| Simulator | Genuine offline Pyodide/xterm: Chromium 136 smoke/renderer fixtures at `1aa7a31`, plus the Chromium 151 rehearsal through all twelve compositions | Headless browser evidence; historical Firefox checks do not qualify every later revision |
| Studio | Actual browser preset/file round trips, recording/replay/seek/loop, Stage exit and mobile pointer access | Hardware transport doubles are labelled synthetic |
| Bridge | Real loopback WebSocket + pyserial pseudo-terminal, then browser-to-native-C LED frames | No physical COM port or USB device |
| Windows browser package | Actions run [47974855865](https://github.com/techrote/PocketPlasma/actions/runs/47974855865), source `1aa7a31`: all 98 corresponding-source files match raw Git blobs; both package inventories, official Python 3.14.10 bytes, isolated wheel imports and HTTP startup independently verified | Actual generated batch-entry execution is the next targeted Windows check |
| Firmware compile | Same run/source: ESP-IDF 6.1 compiled and linked the firmware, including the minimum-tick scheduling correction; the exact five-file artifact inventory and all four declared file hashes match | Unflashed. Capturing the generated component lock/configuration is queued for the next build |
| Native ASCIIomium | Same Windows run/source: all three actual CEF/Pyodide/xterm → serialized VT cases passed, including the explicit Stage case; all nine evidence-file hashes, clean shutdown/profile cleanup and unchanged package verified | Captured VT uses `--no-terminal`; physical terminal interaction and the CEF device picker remain separate |
| Physical board | No execution in this session | USB enumeration, sensor axes/calibration, matrix order, watchdog timing and thermals remain unqualified |
| Sustained operation | [171.55-second Chromium 151 rehearsal](SUSTAINED_QUALIFICATION.md) passed all twelve modes and repeated replay/layout/matrix cycles; earlier failures and executor interruption retained | Three-hour restart is running; no completed multi-hour or leak-free claim |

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
