# PocketPlasma operator acceptance record

Copy this form for one operator session covering the existing work in
[Acceptance](ACCEPTANCE.md), [Hardware](HARDWARE.md) and [Quickstart](QUICKSTART.md).
All checks start **NOT RUN**. Enter observed results and evidence; retain failures
and unrun items. Automated results from another source do not fill this record.

## Session identity

| Identity | Recorded value / evidence reference |
|---|---|
| Operator; date and start/end time with timezone | |
| PocketPlasma source commit and tree (`BUILD.json` or source manifest) | |
| Package filename, ZIP SHA-256 and artifact/run URL; `Verify.cmd` result | |
| Native host source/version and executable hash; CEF/Chromium versions | |
| Installed firmware source and binary hash; artifact identity | |
| Firmware IDF version; dependency lock and `sdkconfig` references | |
| Preserved installed firmware / recovery-route reference | |
| OS/version; CPU/RAM; display size/scaling | |
| Browser/version; profile; full loopback URL including port | |
| Terminal application/version; font/grid; native launch arguments | |
| Board model/revision; mounting orientation; USB connection and power source | |
| Evidence directory; instruments and measurement methods | |

Record unknown identities as **unknown**. Storage belongs to the profile and URL
origin. Normal native launch uses `%LOCALAPPDATA%\PocketPlasma\ASCIIomiumProfile`,
separate from automated qualification's temporary profiles.

## Ordinary browser and interactive native host

Record each environment separately, using the actual browser or Windows terminal
for interactive observations; serialized VT captures do not establish these.

| Check / operation | Ordinary browser result | Interactive native result | Observation / evidence |
|---|---|---|---|
| Launch without a board; move Roll/Pitch/Twist, change compositions, use Keybed/Modulation/LUT. | NOT RUN | NOT RUN | |
| Keyboard/mouse access, resize and narrow layout; inspect popup/alpha behavior, letterboxing and retained focus. | NOT RUN | NOT RUN | |
| Enter Stage, reopen controls with **+**, then **Exit stage** or Escape. Check restored point size/window and usable focus. | NOT RUN | NOT RUN | |
| Save preset; select → **Load** → **Export preset**. Check setup and saved file. | NOT RUN | NOT RUN | |
| **Import preset**, then **Save new**; **Replay file** with an exported take. | NOT RUN | UNSUPPORTED: pinned host cancels file pickers | |
| Record, stop, **Export motion**; replay, pause, seek, change rate and **Rewind**. After inactivity use **Play**; **Simulator** leaves replay. Check retained/exported take. | NOT RUN | NOT RUN | |
| **Capture PNG**, **Export report**; open files and identify terminal-cell image, source and measurements. | NOT RUN | NOT RUN | |
| Quit and relaunch at the same profile/origin; inspect retained presets and restored terminal state. Export the in-memory take before quitting. | NOT RUN | NOT RUN | |

For native exports, launch with `--downloads "C:\path\PocketPlasma-exports"`.
Without that option the host denies downloads; page status alone does not prove
a file was saved. Each native export uses a new `download-…/download.bin` path.
Wait for the host's completion notice, then rename completed JSON exports to
`.json` and PNG captures to `.png`; use the ordinary browser for file imports.
**Ctrl+Alt+Q** closes the native host and its server. Native
Ctrl+C goes to the page; in ordinary-browser mode, Ctrl+C in the server window
stops the server. An open native command overlay consumes Escape first.

If the renderer fails, record the error via **Open diagnostics** → **Export
report**. Export presets/take before repairing assets and reloading; recovery
does not reload automatically. For deleted presets use **Undo delete** or
**Export deleted preset**; if Undo is disabled, export before another deletion
replaces the snapshot. Recovery outcome / evidence: __________

### Native presentation comparison

Record the configurations exercised under Acceptance. The starting rows below
match the automated capture fixture's grid, colour and cap choices; they do not
cover every combination. Add rows for other combinations tested. Record interval,
CPU/RAM, visible issues, and separate rates for worker generation, completed xterm
writes, CEF paints and terminal output where available. Missing measurements stay
unknown; an FPS cap is not a measured rate.

| Terminal grid / colours / FPS cap | Result | Interval, measurements and evidence |
|---|---|---|
| 80×30 / 256 / 10 | NOT RUN | |
| 120×40 / 1024 / 15; Stage | NOT RUN | |
| 160×50 / true colour / 20 | NOT RUN | |

## Physical board observations

For separately authorised work under [Hardware](HARDWARE.md), record the installed
firmware/recovery route above. Host tests, previews and builds do not fill these rows.

| Existing manual check | Result | Observation / evidence |
|---|---|---|
| USB enumeration, intended device identity and explicit browser CDC selection. Record OS port and chooser outcome. | NOT RUN | |
| Actual CEF windowless/Alloy chooser. Record unsupported behavior and separately observe the explicit local bridge from the same package if needed. | NOT RUN | |
| Six static orientations, axis signs/mounting, repeated centre capture, gyro-rate response and BOOT re-centre. Gyro Z is rate, not absolute heading. | NOT RUN | |
| Reconnect/dropout: neutral motion, retained take, recovery with fresh samples. Closed sessions need **Reconnect USB** or **Reconnect bridge**; **Simulator** releases hardware. | NOT RUN | |
| Five-second pixel/row/column/RGB tests: LED index, channel order, rotation/mirrors/serpentine and logical/wire preview. | NOT RUN | |
| Host/device brightness caps and blackout after lost valid output. Record delay, method and conditions against existing firmware watchdog behavior. | NOT RUN | |
| Current/temperature, observation interval, ambient conditions, brightness and measurement method. Follow Acceptance's existing stop conditions for heating, resets or instability. | NOT RUN | |

**Touch: NOT IMPLEMENTED / NOT RUN.** The current candidate emits the reserved
touch field as zero; GPIO4 is the reference, not a button. Do not record physical
touch acceptance from a simulated input. The LED watchdog is not electrical
over-current protection.

## Session outcome

Overall recorded outcome: **NOT RUN**

Observed failures / limitations: ____________________________________________

Unrun or blocked items and next action: _____________________________________

Evidence files / reports / photographs / issue references: __________________

Operator conclusion for this exact source, package and environment: __________
