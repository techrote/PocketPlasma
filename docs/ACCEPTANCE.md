# PocketPlasma acceptance — evidence ladder

Working status for the December 2026 Studio continuation. The [first full integrated checkpoint](evidence/checkpoint-eb34e02.json) records executed results and the two packaging defects found by independent artifact inspection. Mark a result PASS only for the source, toolchain and environment that actually executed it. A newer draft commit does not inherit a binary qualification merely because its tests look similar. The final checkpoint report will identify its exact published source and artifact run.

## Evidence available at this checkpoint

| Gate | Executed evidence | Boundary |
|---|---|---|
| Source ownership | Vendor snapshot compared against the inherited source; adapters remain outside `vendor/plasmaterm` | No upstream donor changes |
| Protocol and motion | Node/Python tests; native C parser, IMU and CDC transmitter under address/undefined sanitizers | Synthetic host execution, not board accuracy |
| Simulator | Genuine offline Pyodide/xterm in Chromium 136 and Firefox 137; all twelve compositions, real completed-cell capture | Headless browser evidence |
| Studio | Actual browser preset/file round trips, recording/replay/seek/loop, Stage exit and mobile pointer access | Hardware transport doubles are labelled synthetic |
| Bridge | Real loopback WebSocket + pyserial pseudo-terminal, then browser-to-native-C LED frames | No physical COM port or USB device |
| Windows browser package | Actions run [47969621141](https://github.com/techrote/PocketPlasma/actions/runs/47969621141), source `eb34e02d0b7933eb79e2cf6541ba9f05f4333c00`: archive, embedded-Python startup and application execution PASS | Independent comparison found CRLF conversion in 15 corresponding-source files; raw-blob export correction is awaiting a replacement artifact |
| Firmware compile | Same run/source: ESP-IDF 6.1 compiled and linked the complete current firmware, including CDC TX and sensor retries; all three flash payload hashes independently matched | Unflashed. Manifest included unshipped compiler probes; selected-payload manifest correction is queued |
| Native ASCIIomium | Same Windows run/source: all three real CEF/Pyodide/xterm → serialized VT cases passed, with clean shutdown/profile cleanup and unchanged package | Captured VT uses `--no-terminal`; physical terminal interaction and the CEF device picker remain separate |
| Physical board | No execution in this session | USB enumeration, sensor axes/calibration, matrix order, watchdog timing and thermals remain unqualified |
| Sustained operation | Short browser and backpressure exercises executed | Multi-hour run is pending; no leak-free or long-run claim |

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
