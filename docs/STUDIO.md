# Interactive-device convergence 002 — Draft/HOLD

## Launch and gallery
Run `python tools/prepare.py` then `python tools/launch.py`, or launch the generated Windows evaluator with Launch.cmd (when a package is actually built). Ordinary browser is the first target. For an existing compatible ASCIIomium binary, use `python tools/launch.py --asciiomium path/to/asciiomium_live.exe`. This is the real donor terminal route, not a new terminal emulator. The initial online package needs CDN access. The successor local-assets route downloads pinned Pyodide 0.28.2, xterm 6.0.0 and fit addon 0.11.0 at build time, records hashes and retains licences; staging rewrites only generated copies. Run `python tools/local_assets.py --output build/assets` and `python tools/prepare.py --assets build/assets`. The offline browser fixture blocks all non-loopback requests; only a successful run establishes offline operation. Windows CEF remains a separate gate.

| Composition | Artistic mechanism |
|---|---|
| Original plasma | Actual upstream sine/radial field |
| Spectral tides | Crossing travelling waves |
| Cellular interference | Warped orthogonal cellular bands |
| Vortex garden | Polar spirals |
| Kaleidoscope | Rotating radial symmetry |
| Julia orbit | Bounded nine-iteration quadratic escape field |
| Ripple basin | Two interfering radial sources |
| Gravity lenses | Softened analytic inverse-distance field, not a particle solver |
| Woven turbulence | Nested sinusoidal coordinate warps |
| Echo lattice | Interleaved analytic wave lattice, not persistent feedback |
| Solar filaments | Polar high-frequency radial bands |
| Polar aurora | Warped vertical bands |

All use the real staged BrowserRuntime, compiled ANSI palette and xterm pipeline. Custom fields are scalar procedural compositions, not physical CFD or persistent particle simulations. The original field uses the upstream renderer, with integrated colour phase instead of a varying absolute-time phase multiplier. Transitions use a 450 ms scalar crossfade; rapid interruption is approximate. Changing modes resets to the composition's mapping defaults. The current mapping, mode and field controls are persisted in one versioned local preset. LUT editing remains the actual donor editor.

## Controls
Tilt and gyro Z rate alter transient parameters and field coordinates. Motion mapping exposes dead zone, range, smoothing, curve and signed axis gains. BOOT/recenter sets neutral; shake can advance the composition or LUT, randomize, or do nothing. Record a bounded raw-motion trace and export JSON; replay runs without hardware and preserves recorded timing. It is motion replay, not bit-exact restoration of palette or creative session state. PNG capture samples real terminal cells. The LED modes explicitly distinguish live background sampling from fallback, motion field, palette animation and status.

## Qualification
Run `node --test tests/*.test.mjs`, `python -m unittest discover -s tests -v`, and the native C parser command in the README. `tests/browser_smoke.py` requires Playwright with Chromium installed and genuine staged browser dependencies. It verifies startup, changing controls, actual background-cell sampling and persistence, not CEF. No physical device is accessed. Full qualification requires real evidence for every applicable gate.

## Commissioning (manual only, separately authorized)
1. Preserve the installed firmware and recovery procedure. Verify the selected build and USB identity before any owner-authorized flashing.
2. Begin with the existing brightness caps, observe idle current, then low-duty colours; monitor temperature and stop on heating, resets or instability. The manufacturer's warning remains applicable.
3. Verify six static orientations, sign/order and neutral repeatability; record tilt and gyro-rate samples, shake and BOOT behavior. No absolute yaw claim.
4. Confirm actual USB CDC enumeration, explicit browser chooser, single transport, CEF chooser if available and local bridge if not.
5. Observe one-pixel RGB and row/column patterns to establish LED order and channel mapping. Confirm blackout after loss of valid host frames and stale IMU, with no change to the hardware brightness cap.
6. Confirm unplug/reconnect, BOOT/RESET recovery and ordinary simulator use without hardware. Touch remains disabled: the official board resources do not establish a qualified capacitive electrode implementation. Verify exact board revision/electrodes independently before any driver is enabled. GPIO4 remains a reserved reference, not a button.
7. Run the real ASCIIomium evaluator at 10/15/20 FPS and compare 256/1024/true-colour. Record frame generation, terminal writes, coalescing, input, resize, CPU/RAM and exit restoration. Do not extrapolate from Chromium headless.

Hardware authority: https://docs.waveshare.com/ESP32-S3-Matrix ; original repository docs/HARDWARE.md. No upstream donor changes, hardware access, flashing or eFuse writes.

Existing compatible ASCIIomium donor package: https://github.com/techrote/ASCIIomium/actions/runs/45124800724/artifacts/14795503048 (donor head 54ae4c52c3d9055c73e20621a265d71c79e8327b). This is a separate donor artifact, not a qualified PocketPlasma binary.

## Adaptive orientation filter
The firmware candidate now uses a time-scaled complementary filter with wrapped angular residual, reduced gravity trust under non-1g acceleration, neutral reinitialization after long sample gaps, and gyro-Z rate only. The independent C fixture compares the previous fixed 0.965 coefficient against the adaptive filter during a synthetic 2g false-tilt interval, checks tracking and bias response, and exercises the ±180° boundary. These are model tests, not physical axis or sensor accuracy evidence. Acceleration near 1g can still mislead either filter; this is not a full quaternion AHRS.
