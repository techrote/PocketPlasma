# PocketPlasma architecture

## Source ownership

PocketPlasma combines three independent runtimes. Its adapters, device protocol, packaging and firmware are owned by this repository. The PlasmaTerm source under `vendor/plasmaterm` remains byte-for-byte pinned to `dfad2ddbdaa62438194a771ad4086ed1c2cfbff0` with its AGPL-3.0 licence. ASCIIomium is an optional, separately built Windows CEF host; its original binary, sources, manifest and notices are preserved together. Neither upstream repository is modified.

The simulator uses genuine PlasmaTerm Python in a Pyodide worker and genuine xterm.js. It needs no physical device. The terminal route adds ASCIIomium's CEF off-screen capture and half-block/ANSI output to the same application.

## Rendering and controls

The display path is Python `BrowserRuntime.step()` → ANSI frame → xterm.js → browser. In ASCIIomium it continues through CEF BGRA capture → terminal resampling/colour quantisation → VT output. Those clocks are independent. Worker production, browser presentation and native terminal emission must be measured separately.

`tools/prepare.py` copies the immutable donor into a replacement staging directory, appends the PocketPlasma Python/browser/worker hooks, and inserts the Studio module and stylesheet. Only a completely constructed replacement displaces the previous usable stage. The pinned asset lock permits local Pyodide, xterm, fit addon and licences; build-time acquisition validates every cached/downloaded payload. Offline packages do not need a CDN at runtime.

The Python adapter supplies twelve procedural compositions, field controls and smooth interrupted transitions. Geometry and frame-invariant work have bounded caches. Donor Keybed, Energy modulation, LUT editor and the original render path remain available. The worker accepts typed bounded controls and one-shot whitelisted donor actions. Motion is a transient effective-parameter overlay: it does not rewrite saved PlasmaTerm configuration or integrate gyro Z into an absolute heading. See [renderer details and measurements](RENDERER.md).

## Motion, recording and source ownership

One controller owns the active source: simulator, replay, direct USB or local bridge. Switching source invalidates pending connection/import callbacks and immediately clears transient effects. Blur, hidden-page suspension, stale device samples and worker-heartbeat expiry have independent neutralisation paths. A worker-side 750 ms lease prevents old motion persisting if the main page stops sending updates.

Raw samples pass through finite/range validation, calibration, dead zone, signed mapping and time-based smoothing. Recording stores validated raw samples, mapping and neutral pose, capped at ten minutes or 18,000 samples. Replay precomputes mapped samples, uses a bounded event batch, and does not replay historical button/shake actions on seek. It reproduces motion timing and calibration, not an entire creative session or bit-exact rendered frames.

Named artistic presets are independent of matrix wiring settings. A failed/denied storage operation leaves the active session usable and exposes file export. Imported presets/recordings are versioned and validated before application.

## Matrix return path

Completed xterm background cells → bounded linear-light 8×8 sampling → logical preview → rotation/mirrors/serpentine permutation → wire preview → host brightness limit → one hardware transport → CRC/sequence parser → GPIO14 RMT output.

The sampler uses xterm's public RGB/indexed-background APIs, caches complete frames rather than intermediate asynchronous writes, and expires stale render data. At most 1,024 source cells are read for a sample. No available completed frame is labelled as a real capture unless it came from that path; procedural fallback, palette and status modes have distinct labels. PNG capture similarly uses actual completed terminal cells.

Host output runs at most ten times per second, defaults to 18% brightness and cannot exceed 25%. Firmware independently scales each pixel to a 24/255 maximum component. Matrix commissioning is an explicit five-second action with immediate cancellation on source, layout, focus or freshness changes. The previews establish software ordering only; physical LED order, RGB/GRB mapping and thermal behaviour still require the board.

## Bounded transport and firmware

Direct WebSerial obtains permission only from Connect USB, explicitly asserts CDC DTR readiness, and has one in-flight plus one newest unsent LED packet. Disconnect cancels readers/writers, releases locks and fences late callbacks; writes and cleanup have deadlines. Desktop browser support does not establish the CEF chooser.

The opt-in Python bridge binds `127.0.0.1:8765`, accepts only the configured loopback HTTP Origin, allows one client and forwards only typed protocol messages. Separate serial and WebSocket tasks drain input independently of slow output. It retains a reboot Hello plus newest unsent IMU record, and one newest LED packet. This origin boundary is not authentication against a malicious local process. `--web-port` must match the launcher when using a nondefault port.

Serial reads retain a 50 ms timeout and writes a 300 ms timeout. On disconnect or cancellation, the bridge requests read/write cancellation and joins its owned executor work before releasing the serial handle or client slot. Repeated cancellation and global task shutdown cannot detach that work; cancellation propagates after cleanup, and operations are not retried. The [ownership regression record](evidence/bridge-003-owned-cancellation.json) separates controlled-thread shutdown proofs from actual WebSocket/PTY checks. These guarantees depend on the bounded driver operations finishing, not on forcefully stopping an OS thread.

The device parser recovers from damaged/truncated frames, rejects bad CRC/sequence, drains bounded input and presents only the newest accepted LED state per loop. The CDC transmit queue finishes each partially written JSON record before beginning another, preserves Hello and replaces unsent telemetry. A 600 ms accepted-LED watchdog blanks the matrix; a 750 ms sensor freshness gate inhibits output. IMU initialisation retries without allocating repeated I2C buses.

Orientation uses a gravity unit vector rotated by all three body gyro rates, with time-scaled accelerometer correction weighted by gravity trust. This fixes cross-axis tilt coupling without claiming absolute yaw. False acceleration near 1 g and physical mounting/axis errors remain limitations.

## Delivery and evidence

The Windows browser evaluator includes a pinned embedded Python runtime, offline staged assets, complete corresponding source and a manifest/verifier. The optional complete evaluator additionally includes the unchanged verified ASCIIomium distribution. Source IDs, payload hashes and launch commands are described in [delivery](DELIVERY.md).

Host unit tests, real offline Chromium/Firefox tests, a pseudo-terminal bridge fixture, Windows package startup, native CEF rendering and physical commissioning establish different facts. [Acceptance](ACCEPTANCE.md) records those levels separately. No software test establishes USB enumeration, CEF device-picker permission, correct board axes, wiring, temperature or electrical protection.

The unchanged ASCIIomium donor disables the CEF sandbox and is unsigned; the current evaluator is intended for the trusted local application. Physical touch is reserved and intentionally emits zero. No HID, Wi-Fi or BLE is enabled by this firmware.
