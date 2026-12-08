# PocketPlasma

**A motion-controlled colour instrument: PlasmaTerm in a browser or ASCIIomium terminal host, with an optional ESP32-S3 8×8 matrix companion.**

PocketPlasma combines the genuine pinned [PlasmaTerm](https://github.com/techrote/PlasmaTerm/tree/web-v0.1a/web) Python/WASM renderer, xterm.js, [ASCIIomium](https://github.com/techrote/ASCIIomium)'s terminal-rendered Chromium host, and an independent USB CDC firmware candidate for the Waveshare ESP32-S3-Matrix. The simulator works without hardware.

**Status: Experimental / Draft / HOLD.** Development continues cumulatively from [PR #6](https://github.com/techrote/PocketPlasma/pull/6) in [PR #7](https://github.com/techrote/PocketPlasma/pull/7). Physical board and owner interactive acceptance remain explicit gates. No automatic merge or flashing.

![PocketPlasma Studio showing the live Vortex garden composition beside simulated motion controls](docs/images/studio-desktop.png)

An actual local-browser Studio session with simulated motion. [Stage view and capture details](docs/SCREENSHOTS.md) show the presentation layout and identify the source used for these illustrative images.

## Try it

For an extracted Windows evaluator, run **`000PLAY.bat`**. The complete terminal-host evaluator also provides **`Launch-ASCIIomium.cmd`**. Packages include their runtime assets, source, licence notices and a file verifier.

Get candidate packages from a successful [bounded qualification run](https://github.com/techrote/PocketPlasma/actions/workflows/pocket-qualification.yml), under **Artifacts**. Choose `PocketPlasma-Windows-x64-local-assets-evaluator` for the browser evaluator or `PocketPlasma-ASCIIomium-Windows-x64-complete-evaluator` for the package with the terminal host. Check that run's source commit and evidence; a later branch head may have different qualification results. GitHub downloads an artifact ZIP containing the evaluator ZIP and its `.sha256` file. Extract that wrapper, then extract the entire enclosed evaluator ZIP to obtain the `PocketPlasma/` folder and its launchers.

From source:

```powershell
python tools/local_assets.py --output build/assets
python tools/prepare.py --assets build/assets
python tools/launch.py
```

The first command downloads and verifies the pinned dependencies. Later launches can operate entirely from local assets. Open the printed loopback URL, normally **http://127.0.0.1:8000/web/**. See [the quickstart](docs/QUICKSTART.md) for an alternate port, the explicit serial bridge, and terminal-host launch.

## The instrument

- **Twelve compositions** run through the real Python/ANSI/xterm pipeline: original plasma, travelling waves, cellular interference, vortices, kaleidoscope, Julia orbit, ripples, analytic gravity lenses, woven turbulence, echo lattice, solar filaments and aurora.
- **Direct transient motion** reshapes frequency, hue rate, radius, speed and coordinates while preserving PlasmaTerm's saved configuration, palette editor, Keybed and Energy modulation. Gyro Z is a rate, never an absolute heading.
- **A usable Studio workspace** fits desktop and narrow screens, retains the original movable windows, and keeps an explicit way out of Stage view. Manual sliders and smooth motion paths are always available without a board.
- **Named local presets** support independent snapshots, explicit replacement, export, ordinary-browser file import, deletion undo and exportable local recovery when storage is unavailable or another tab changes the library.
- **Motion recording and replay** preserve raw samples and calibration, with pause, seeking, loop, playback speed and bounded capacity. Source changes and interruptions finish the current take safely.
- **Actual-frame capture and matrix sampling** read terminal background colours. Filtered 8×8 sampling and colour smoothing avoid checkerboard aliasing; stale or unavailable renderer data is labelled honestly.
- **Bounded device transport** provides an explicit WebSerial chooser and an opt-in loopback bridge. Slow consumers retain the newest unsent state; stale input, source changes and disconnects neutralize motion.
- **Independent candidate firmware** combines accelerometer and all three body-axis gyro rates into gravity-referenced tilt, accepts CRC-validated LED frames, recovers damaged framing, preserves complete telemetry lines under backpressure, and keeps conservative brightness/watchdog limits.

The pinned native host requires `--downloads DIR` for exports and cancels local file pickers. Use the ordinary browser for **Import preset** and **Replay file**; native sessions can record and play a take in memory. [Quickstart](docs/QUICKSTART.md) explains completed export paths and recovery.

Procedural compositions are analytic fields. They do not claim fluid, particle or persistent feedback simulation. A motion trace does not restore an entire artistic session.

## Documentation

| Guide | Purpose |
|---|---|
| [Quickstart](docs/QUICKSTART.md) | Browser, portable Windows, ASCIIomium and explicit device launch |
| [Studio](docs/STUDIO.md) | Compositions, mapping, presets, replay and matrix commissioning |
| [Architecture](docs/ARCHITECTURE.md) | Ownership, staged adapters, frame clocks and failure behavior |
| [Renderer](docs/RENDERER.md) | Optimizations, numerical preservation and measured performance scope |
| [Browser measurements](docs/BROWSER_PERFORMANCE.md) | Matched-source compute and terminal-write evidence |
| [Sustained qualification](docs/SUSTAINED_QUALIFICATION.md) | Real-time recording/replay campaign, completed rehearsals and interruptions |
| [Graphics experiment](docs/GRAPHICS_EXPERIMENT.md) | Isolated opt-in WebGL prototype and its negative software-renderer result |
| [Delivery](docs/DELIVERY.md) | Exact-source offline packages, locked assets, donor provenance and verification |
| [Protocol](docs/PROTOCOL.md) | Typed telemetry and fixed RGB/CRC binary framing |
| [Hardware](docs/HARDWARE.md) | Board pins, candidate firmware and manual acceptance |
| [Acceptance](docs/ACCEPTANCE.md) | Executed evidence and the remaining gates |

## Development checks

```powershell
node --test tests/*.test.mjs
python -m unittest discover -s tests -v
```

Native C fixtures cover framing recovery, orientation math and partial telemetry writes. Optional real-browser and pseudo-terminal campaigns exercise the actual renderer and bridge. The existing bounded workflow builds source-exact Windows packages and the ESP-IDF target; browser or host success never establishes physical USB, sensor orientation, LED wiring or thermals.

## Source ownership and licences

`vendor/plasmaterm/` remains a byte-for-byte snapshot of upstream commit **`dfad2ddbdaa62438194a771ad4086ed1c2cfbff0`**, including its **AGPL-3.0** licence. All PocketPlasma adapters live outside the vendor tree and are appended only to generated staging copies. Offline packages include complete corresponding PocketPlasma source and dependency notices.

The optional ASCIIomium donor is separately pinned and included unchanged with its own provenance and notices. It remains an unsigned candidate with the donor's existing sandbox posture. PocketPlasma does not modify ASCIIomium, PlasmaTerm, TiltMouse, CyberSand, or shared CI upstreams.

Hardware references are [Waveshare's ESP32-S3-Matrix documentation](https://docs.waveshare.com/ESP32-S3-Matrix) and the [TiltMouse board pin contract](https://github.com/techrote/ESP32-QMI8658C-TiltMouse/blob/main/components/board/include/tiltmouse/board_pins.h). This separate demonstration firmware emits no HID mouse reports and uses no ESP-NOW, Wi-Fi or BLE. Capacitive touch remains disabled pending verified electrodes and physical qualification.
