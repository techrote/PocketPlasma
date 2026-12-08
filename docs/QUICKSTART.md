# Start PocketPlasma

PocketPlasma runs the genuine pinned PlasmaTerm Python/WASM renderer through xterm.js. The simulator works without an ESP32. The optional ASCIIomium package hosts the same application through CEF and terminal colour blocks.

## Portable Windows evaluator

If downloading from GitHub Actions, first extract its artifact ZIP to obtain the enclosed evaluator ZIP and `.sha256` file. Then extract the **whole** evaluator ZIP to a writable directory; the resulting `PocketPlasma/` folder contains `START-HERE.txt` and the launchers. The sidecar checksum identifies the enclosed evaluator ZIP, while GitHub's artifact digest identifies the outer download. Run `Verify.cmd` to check its file inventory, then open `000PLAY.bat` or `Launch.cmd`. A local server opens the Studio in your ordinary browser. Keep the server window open while using the application; Ctrl+C in that window stops it.

The complete evaluator also includes `Launch-ASCIIomium.cmd`. Run that in Windows Terminal for the terminal-host presentation. The original donor remains unchanged; its version, source, hashes and notices are recorded in `ASCIIOMIUM.json` and `asciiomium/`. Direct CEF WebSerial selection and physical terminal interaction still need owner acceptance.

To open directly in the larger presentation view from PowerShell, use `.\Launch.cmd --stage`, or `.\Launch-ASCIIomium.cmd --stage` with the complete evaluator. **Exit stage** or Escape returns to the Studio controls while retaining the donor window and point size. Launching without this option opens the normal Studio.

The native host uses **Ctrl+Alt+Q** to quit; closing it also stops its local server. Ctrl+C is forwarded to the page in native interactive mode. If the host's command overlay is open, Escape closes that overlay first. These are the [pinned host's documented controls](https://github.com/techrote/ASCIIomium/blob/935d90461b8c9a2f2edc04391d54a0656690f593/docs/INPUT_MODEL.md); physical terminal-keyboard acceptance remains separate.

Native PNG, motion, preset and diagnostic exports require an explicit download directory. For example, choose a folder and launch with:

```powershell
.\Launch-ASCIIomium.cmd --stage --downloads "C:\Users\YourName\Documents\PocketPlasma-exports"
```

Without `--downloads`, the native host denies downloads. Each accepted export uses a new `download-…` subfolder containing `download.bin`; the page's suggested filename is not retained. Wait for the host's completion notice and check its reported path. Rename a completed preset, motion or diagnostic export to a meaningful `.json` filename, or a PNG capture to `.png`, before opening it. A page export status alone cannot confirm that the host saved the file; cancelled/interrupted files may be incomplete.

The pinned native host deliberately cancels local file pickers, so **Import preset** and **Replay file** need the ordinary browser. Native sessions can still save/load their own named presets, record and **Play take** in memory, and export with the launch option above. Browser and native profiles keep separate libraries. See [delivery](DELIVERY.md) for the exact donor policy and evidence boundary.

The CI evaluator packages bundle Python, Pyodide, xterm, the serial bridge dependencies and their licences. Startup does not need a Python installation or CDN access. `BUILD.json` identifies the exact integration commit; `source/` contains the complete corresponding PocketPlasma source. See [delivery and verification](DELIVERY.md) for source authentication and packaging commands.

If port 8000 is already occupied:

```powershell
.\Launch.cmd --port 8001
```

Do not delete another application's files or stop an unrelated process to make that port available.

## Launch from source

Use Python 3.11 or newer and a modern browser. Acquire the pinned runtime assets once while online, then stage and launch:

```powershell
python tools/local_assets.py --output build/assets
python tools/prepare.py --assets build/assets
python tools/launch.py
```

Open the loopback URL printed by the launcher, normally **http://127.0.0.1:8000/web/**. Verified cached assets can be reused without network access. A failed asset check preserves the previous usable staged site.

For a quick online development launch, `python tools/prepare.py` stages the donor's pinned CDN references. That mode requires network access and is distinct from the local-assets package.

To use a separately installed compatible ASCIIomium binary:

```powershell
python tools/launch.py --asciiomium "C:\path\asciiomium_live.exe"
```

The launcher owns both the HTTP server and that host process. Ctrl+Alt+Q closes the native host and its local server. Add `--downloads DIR` to enable exports from that host. In ordinary-browser mode, close the server with Ctrl+C in its terminal window.

## Make a first composition

Choose a composition, then move **Roll**, **Pitch**, and **Twist rate**, or choose a smooth simulated motion path. **Field scale** and **Motion intensity** work across the gallery. **Re-centre** captures the current roll/pitch neutral; twist remains an angular rate.

**Prev LUT**, **Next LUT**, and **Palette editor** retain the real PlasmaTerm palette controls. The donor toolbar still exposes the Keybed, modulation, font size, background and frame target. **Free windows** restores the donor's movable workspace. **Stage view** enlarges the visual field and retains an explicit exit and access to the Studio.

Use **My presets** to name, save, replace and export a Studio setup; file import is available in the ordinary browser. Native exports require `--downloads DIR`. Presets store PocketPlasma's composition, field controls, mapping and companion mode. PlasmaTerm's palettes remain in its own editor. If local browser storage is unavailable, the simulator and in-memory presets still work; export anything you want to retain.

Saved presets belong to the browser profile and exact page origin. `localhost` and `127.0.0.1`, or different server ports, have separate stores. Use preset files to move setups between ordinary-browser origins. Native sessions can export outward but cannot import files. Normal native launch uses the persistent `%LOCALAPPDATA%\PocketPlasma\ASCIIomiumProfile`; native qualification uses isolated temporary profiles.

**Record & replay** captures raw motion and its calibration. Play the take, pause it, use **Rewind**, scrub the timeline, loop it, or choose ¼× through 2× speed. Recording stops at ten minutes or 18,000 samples, whichever comes first. A source or mapping change, manual **Re-centre**, or page inactivity finishes the current take. A BOOT re-centre event within the raw samples is retained for replay. Export a take before reloading or leaving the page; it is held in memory. These files are motion traces, not complete palette/creative-session recordings.

Returning after the page became inactive leaves replay paused; choose **Play** to resume. Choose **Simulator** to leave replay and restore the live sliders. Mapping controls show the recorded mapping during replay.

**Capture PNG** exports actual terminal cell colours. The 8×8 companion identifies whether it is sampling live terminal backgrounds or showing a procedural fallback.

If **Renderer unavailable** appears, the panel shows the startup error while the simulator, motion recording and preset tools remain usable. Choose **Open diagnostics**, then **Export report** to retain the failure details. Export your motion take and presets before restoring the missing renderer files or connection and reloading the page. The application does not reload automatically.

## Connect an explicitly chosen board

The independent firmware is a candidate for the Waveshare ESP32-S3-Matrix. Read [hardware commissioning](HARDWARE.md) before any separately authorized flashing. The application never flashes hardware or selects a serial device automatically.

**Direct WebSerial:** click **Connect USB** in a supporting secure-context browser, then select the intended PocketPlasma CDC device. A browser exposing WebSerial does not prove that CEF's permission chooser works.

**Local bridge:** Firefox and runtimes without a usable WebSerial chooser can use the explicit local bridge. In a portable CI evaluator, open a separate PowerShell terminal in the extracted folder and run `.\Bridge.cmd --port COM5`; `.\Bridge.cmd --list-ports` lists OS port descriptions without opening a device. No system Python, pip or runtime download is needed.

From source, install the two versions used by the qualification workflow and
portable package, then run:

```powershell
python -m pip install "pyserial==3.5" "websockets==15.0.1"
python tools/serial_bridge.py --port COM5
```

Replace `COM5` with the actual intended device port; no port is inferred. Then click **Local bridge**.

If you need to inspect the operating system's port names first, run `python tools/serial_bridge.py --list-ports`. This reports descriptions and available USB IDs without opening or selecting a device. A description alone does not establish that the PocketPlasma firmware is installed.

With a non-default web-server port, use the matching origin port:

```powershell
python tools/launch.py --port 8001
python tools/serial_bridge.py --port COM5 --web-port 8001
```

Run those commands in separate terminals. The bridge binds only `127.0.0.1:8765`, permits the exact selected localhost/127.0.0.1 browser origins, and owns one device session at a time. It relays only validated telemetry and fixed LED packets. Origin filtering is not authentication against other local programs.

Missing sensor data neutralizes controls and inhibits browser LED writes after 750 ms. The renderer also expires stale motion independently. The firmware blanks stale LED output and retains its separate brightness limit. **Simulator** disconnects hardware and returns to the hardware-free controls.

Fresh samples resume motion on a connection that is still open. A closed connection needs **Reconnect USB** or **Reconnect bridge**; devices are not reopened automatically. In either case, fresh motion is required before LED writes resume. A stopped recording remains available to play or export, and recording resumes only when you choose **Record** again.

## Run the focused checks

```powershell
node --test tests/*.test.mjs
python -m unittest discover -s tests -v
```

With a C compiler, build `tests/test_pocket_protocol.c`, `tests/test_pocket_imu.c` and `tests/test_pocket_tx.c` against their matching `firmware/main/pocket_*.c` sources. The IMU fixture also links the math library on Unix (`-lm`).

Optional real-browser checks use Playwright 1.52.0 with its Chromium installed:

```powershell
python tests/browser_smoke.py --site build/site --offline --output build/browser-result.json
```

On POSIX, `tests/bridge_loopback.py` uses actual WebSockets, pyserial and pseudo-terminal streams; `tests/browser_bridge.py` extends that path through a real browser and the native packet parser. These fixtures never substitute a physical USB port, and their success does not qualify a board.

See [acceptance evidence](ACCEPTANCE.md) for the separation between host, browser, Windows CEF and physical tests.
The blank [operator acceptance record](OPERATOR_ACCEPTANCE.md) provides a place to record the remaining manual observations and their exact source and environment.
