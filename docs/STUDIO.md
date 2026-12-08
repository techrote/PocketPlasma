# PocketPlasma Studio — Draft/HOLD

## Workspace and gallery

Launch the offline staged application or the portable evaluator using [Quick start](QUICKSTART.md). The default Studio fits the plasma field beside grouped controls; smaller screens use a vertical layout. **Free windows** restores the donor window layout. **Stage** puts the field first and provides a visible exit control. Donor Keybed, Modulation, LUT, foreground/background and FPS controls remain reachable.

Tab and Shift+Tab move through controls; Enter or Space activates buttons. Opening a donor panel moves focus into that panel, and its minimise button returns focus to the matching toolbar control. The Studio's **−** and **+** buttons collapse and expand its controls.

In Stage, **Exit stage** and Escape restore the previous window and point size, including when the palette editor has focus. Outside Stage, Escape retains PlasmaTerm's existing behavior: it clears a palette selection or cancels an edited colour when focus is in that editor; elsewhere it resets the donor window layout and point size. The native host's command overlay handles Escape first when open. Use Ctrl+Alt+Q to quit that host; see [Quickstart](QUICKSTART.md).

| Composition | Mechanism |
|---|---|
| Original plasma | Upstream sine/radial field |
| Spectral tides | Crossing travelling waves |
| Cellular interference | Warped orthogonal cellular bands |
| Vortex garden | Polar spirals |
| Kaleidoscope | Rotating radial symmetry |
| Julia orbit | Bounded nine-iteration quadratic escape field |
| Ripple basin | Two interfering radial sources |
| Gravity lenses | Softened analytic inverse-distance field |
| Woven turbulence | Nested sinusoidal coordinate warps |
| Echo lattice | Interleaved analytic wave lattice |
| Solar filaments | Polar high-frequency radial bands |
| Polar aurora | Warped vertical bands |

All run through the real staged Python/Pyodide, ANSI palette and xterm pipeline. They are procedural fields; names do not imply fluid dynamics, particle simulation or persistent feedback. Studio exposes motion intensity and field scale alongside the donor's field controls. A 450 ms transition begins from the currently visible mixture even when interrupted by another selection. The original field respects scale; donor frequency/radius controls affect the added fields.

## Motion and creative presets

Use manual tilt sliders or a demo path without hardware. Mapping provides range, dead zone, smoothing, curve and signed axis gains. Re-centre stores a neutral pose for the active mapping. BOOT rising edge re-centres; shake may select a composition/LUT, randomise, or do nothing. Physical touch is reserved and not yet driven.

Motion changes transient effective values; it does not write the donor's saved configuration. Lost device data, page inactivity and expired worker heartbeats return those values to neutral. Simulator, replay and physical transport status are shown separately. On an open device connection, fresh samples restore motion after a stale interval. After a disconnect, use **Reconnect USB** or **Reconnect bridge**; choosing **Simulator** releases the hardware session. LED writes require a connected device with fresh motion.

Named presets save artistic controls and mapping. **Save new** creates a preset, **Replace selected** updates the selected one, and **Delete** offers **Undo delete**. Import/export use the versioned `pocket-studio-preset-v1` format. Preset names and imported settings are validated. If browser storage is unavailable/full, the current session remains usable and files provide an explicit way to retain work. Matrix wiring settings are independent of artistic presets.

File imports (**Import preset** and **Replay file**) use an ordinary browser; the pinned ASCIIomium host cancels file pickers. Native exports require `--downloads DIR` and use a fresh `download-…/download.bin` path for each file. Check the host's completion notice and reported path, then rename completed JSON exports to `.json` or PNG captures to `.png`; see [Quickstart](QUICKSTART.md). An export status reports a request, so confirm each completed file before reloading, replacing a take or discarding a retained preset. Native sessions can load their saved presets and record/play a take in memory.

Selecting a saved name chooses the library entry; **Load** applies it to the controls. **Export preset** saves the current controls using the name field, so select and load a saved entry before exporting it. **Import preset** applies the file to the current controls; choose **Save new** to add that setup to the named library.

**Load** also cancels older pending preset and motion imports. Their later
completion or read error cannot replace the chosen setup, its saved current
state, retained take or status. The [named-load ownership record](evidence/studio-003-preset-load-ownership.json)
identifies the reproduced races and focused regression scope.

Browser profiles and URL origins have separate preset libraries. Changing between `localhost` and `127.0.0.1`, or changing the server port, selects another store. Files transfer presets between ordinary-browser profiles and origins; native sessions can export outward. [Quickstart](QUICKSTART.md) identifies the persistent profile used by normal native launch; the native qualification fixture uses temporary isolated profiles instead.

Before changing the stored library, a tab checks that it still matches the library that tab loaded or last saved. If another document changed it, this tab keeps its edits in memory and leaves the stored library untouched. The count and storage note identify presets kept only in this tab. Export any current unsaved setup with **Export preset**, and stop/export any motion take first. Then select each local entry, choose **Load**, and **Export preset**; use **Export deleted preset** for a retained deletion. Confirm the completed files before reloading to read the stored library. There is no automatic merge or reload.

An unreadable or invalid library at startup also blocks library writes for that tab; export local work before resolving storage and reloading. A later storage-read or quota failure can retry against the last accepted stored data. This check detects stale snapshots, but `localStorage.getItem()` and `setItem()` are not an atomic transaction: it does not guarantee safety for simultaneous writes. Keep one editing tab when a shared library matters.

The library holds 24 presets. Delete retains one preset for **Undo delete** or **Export deleted preset** until the next deletion or page reload. If saving a new preset fills the freed slot, Undo is disabled and the capacity note identifies the retained preset. Export it and confirm the file before deleting another item; the file can be imported in an ordinary browser after making space. Exporting the retained preset leaves the current composition and saved library intact.

## Recording, replay and capture

A take records validated raw motion, neutral pose, mapping and initial filter/held-button state for at most ten minutes or 18,000 samples, whichever comes first. Source or mapping changes, manual **Re-centre**, stale device input and page inactivity finish the take. BOOT re-centre events in the raw samples remain part of the trace. Files are limited to 6 MiB and use `pocket-motion-v1`. This is a motion trace, not a recording of the complete palette, application configuration, field clock or final video.

Use **Play take** for the current take or, in an ordinary browser, **Replay file** to open an exported trace. Play, pause, **Rewind**, scrub and loop are available, with quarter, half, normal and double speed. Seeking does not re-fire old shake/touch actions. Large catch-up intervals skip superseded events and deliver at most 120 per update. Pause, Rewind and completion neutralise transient motion. Returning to the page after inactivity leaves replay paused until **Play** is chosen. Choose **Simulator** to leave replay; mapping is read-only during replay. Importing a file cannot replace a newer source choice that happened while it was being read.

A file that finishes loading while the page is inactive is loaded paused; returning to the page does not start it. Starting a new take also cancels an older pending import. Its later completion or read error cannot replace the newer take or its status. The [original host regression record](evidence/studio-003-replay-import-review.json) preserves the reproduced failures and fixes. The subsequent [source `1dbfe122` delivery audit](evidence/delivery-1dbfe12.json) records the actual browser checks passing, with delayed file completion and page lifecycle drivers explicitly identified as synthetic.

The most recent take is held in memory. Export it and confirm the completed file before leaving or reloading the page, or before finishing a new take that will replace it. Starting and stopping an empty take preserves the previous one. Reaching a limit or losing a device finishes the current take without automatically starting another.

PNG capture reads the completed terminal background cells; it is a pixel representation of the plasma field. It is not a screenshot of the surrounding UI or the independently quantised terminal host. PNG exports follow the same file-handling requirements above.

## Matrix companion

The preview names its source: live xterm background, procedural fallback, motion field, palette or status. A completed live sample expires after 750 ms if rendering stops; page hiding and renderer failure invalidate it immediately. Host brightness defaults to 18%, caps at 25%, and firmware separately enforces a 24/255 per-pixel peak component.

Rotation, horizontal/vertical mirrors and serpentine rows are persisted for this browser/device setup. The **logical** preview shows the source image; the **wire** preview shows the transmitted ordering. Those settings help commission different physical arrangements without changing the creative preset.

Commissioning patterns require an explicit action, last at most five seconds and stop on inactivity, source/layout changes or stale input. They retain the same caps. Use one-pixel, row/column and RGB patterns during an authorised board session to identify physical index and channel order. A correct software preview does not establish wiring or thermal safety.

## Measured diagnostics

The optional Diagnostics section separates worker production from completed browser presentation. Rates come from actual counter deltas over displayed time windows; unavailable measurements stay unavailable. It shows compute/write time, frame/coalescing counts, sample age and transport validation/replacement counters. These are browser observations, not GPU utilisation or physical board measurements.

**Export report** saves those observations, the current setup and available source provenance as JSON. Integration and upstream donor commits are separate. **Restart measurement** starts a fresh display/input window without resetting the renderer or changing the scene. A report does not establish hardware acceptance or long-term stability by itself.

If the renderer fails to load, **Renderer unavailable** exposes the retained error and **Open diagnostics** opens this section. Motion recording, simulator controls and preset exports remain usable. Export work before repairing the missing assets or connection and reloading; the page never reloads itself to recover. PNG capture and palette operations need a working renderer. Native-host exports also require the launcher download opt-in described in [Quickstart](QUICKSTART.md).

## Qualification and limits

[Acceptance](ACCEPTANCE.md) separates real browser, native CEF, protocol/bridge, firmware-build and physical evidence. The integrated host tests and repeatable browser fixtures cover the intended user flows and adverse source races. Actual sensor axes, matrix orientation, USB/CEF permission and thermal behaviour require physical observations.

The gravity-vector filter uses all body gyro axes and accelerometer correction with reduced trust away from 1 g. This prevents the independent-Euler cross-axis error and reduces a tested false-tilt response under 2 g. Acceleration close to 1 g can still mislead the estimate, and Euler roll is ambiguous near vertical pitch. Gyro Z is angular rate only, never absolute yaw.
