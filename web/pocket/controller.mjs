/* PocketPlasma Studio: transient controls around the pinned PlasmaTerm runtime. */
import './stage-keyboard.mjs';
import {MotionMapper, validateMapping} from './motion.mjs';
import {dimRgb, matrixFrame, smoothRgb, paintPreview, mapMatrixFrame, COMMISSIONING_PATTERNS, DEFAULT_MATRIX_LAYOUT} from './led.mjs';
import {WebSerialTransport, LocalBridgeTransport} from './transport.mjs';
import {MatrixCompanion} from './companion.mjs';
import {MeasurementWindow, workerMeasurement, rendererStatus, measuredNumber, parseProvenance} from './diagnostics.mjs';
import {
  COMPOSITIONS, availableStorage, loadPreset, savePreset, validatePreset, PresetLibrary,
  presetFile, parsePreset, MAX_PRESETS, MAX_PRESET_BYTES, MotionRecording, ReplayTimeline, parseRecording,
  formatDuration, DEMO_PATTERNS, demoMotion, download,
} from './studio.mjs';
import {MAX_RECORDING_BYTES} from './recording.mjs';

const root = document.createElement('section');
root.id = 'pocket-controller';
root.setAttribute('aria-labelledby', 'pp-title');
root.innerHTML = `
  <header class="pp-header">
    <div><strong id="pp-title">POCKET<span>PLASMA</span></strong><small>Motion colour studio</small></div>
    <span id="pp-mode" class="pp-badge">SIM</span>
    <button id="pp-stage-exit" hidden>Exit stage</button>
    <button id="pp-collapse" class="pp-icon" aria-label="Collapse studio" aria-expanded="true" aria-controls="pp-body">−</button>
  </header>
  <div id="pp-body">
    <section class="pp-section pp-compose" aria-labelledby="pp-compose-title">
      <div class="pp-section-heading"><h2 id="pp-compose-title">Composition</h2><span id="pp-engine">Starting renderer…</span></div>
      <div id="pp-renderer-failure" class="pp-renderer-failure" role="status" aria-live="polite" hidden>
        <strong>The renderer is unavailable</strong>
        <p id="pp-renderer-error"></p>
        <p class="pp-help">Motion controls, recordings and presets still work. Export your work and confirm the completed files before reloading. Check the local launcher or missing renderer files, then reload this page to try again.</p>
        <button id="pp-renderer-diagnostics">Open diagnostics</button>
      </div>
      <div class="pp-selector">
        <button id="pp-comp-prev" class="pp-icon" aria-label="Previous composition">‹</button>
        <select id="pp-composition" aria-label="Composition" aria-describedby="pp-description"></select>
        <button id="pp-comp-next" class="pp-icon" aria-label="Next composition">›</button>
      </div>
      <p id="pp-description" class="pp-description"></p>
      <div class="pp-two">
        <label for="pp-intensity">Motion intensity <output id="pp-intensity-o" for="pp-intensity"></output><input id="pp-intensity" type="range" min="0" max="2" step=".05"></label>
        <label for="pp-scale">Field scale <output id="pp-scale-o" for="pp-scale"></output><input id="pp-scale" type="range" min=".5" max="2" step=".05"></label>
      </div>
      <div class="pp-row">
        <button id="pp-stage" aria-pressed="false">Stage view</button>
        <button id="pp-palette">Palette editor</button>
        <button id="pp-shot">Capture PNG</button>
        <button id="pp-fit" aria-pressed="true" title="Switch between a fitted instrument workspace and PlasmaTerm’s movable windows">Free windows</button>
      </div>
    </section>

    <details id="pp-motion-section" class="pp-section" open>
      <summary><span>Motion</span><span id="pp-source-label" class="pp-summary-note">Simulator</span></summary>
      <div class="pp-detail-body">
        <div class="pp-row pp-source-buttons" role="group" aria-label="Motion source">
          <button id="pp-sim" aria-pressed="true">Simulator</button>
          <button id="pp-usb" aria-pressed="false">Connect USB</button>
          <button id="pp-bridge" aria-pressed="false">Local bridge</button>
        </div>
        <p id="pp-source-help" class="pp-help">No hardware needed. Move the sliders or choose a motion path.</p>
        <fieldset id="pp-simulator">
          <legend class="pp-sr-only">Simulated motion</legend>
          <div class="pp-two pp-demo-controls">
            <label for="pp-demo">Motion path<select id="pp-demo"></select></label>
            <label for="pp-demo-speed">Path speed <output id="pp-demo-speed-o" for="pp-demo-speed">1×</output><input id="pp-demo-speed" type="range" min=".25" max="2" step=".25" value="1"></label>
          </div>
          <label for="pp-roll">Roll <output id="pp-roll-o" for="pp-roll">0°</output><input id="pp-roll" type="range" min="-45" max="45" step="1" value="0"></label>
          <label for="pp-pitch">Pitch <output id="pp-pitch-o" for="pp-pitch">0°</output><input id="pp-pitch" type="range" min="-45" max="45" step="1" value="0"></label>
          <label for="pp-twist">Twist rate <output id="pp-twist-o" for="pp-twist">0°/s</output><input id="pp-twist" type="range" min="-250" max="250" step="1" value="0"></label>
        </fieldset>
        <div class="pp-row">
          <button id="pp-center">Re-centre</button><button id="pp-shake">Shake</button>
          <button id="pp-prev">Prev LUT</button><button id="pp-next">Next LUT</button>
        </div>
        <div id="pp-info" class="pp-telemetry" aria-live="off">X 0.00 · Y 0.00 · Twist 0.00</div>
        <details id="pp-mapping-section" class="pp-nested">
          <summary>Mapping &amp; calibration</summary>
          <p id="pp-mapping-help" class="pp-help">Gyro Z is a turn rate. Re-centre captures your current roll and pitch.</p>
          <fieldset id="pp-mapping"><legend class="pp-sr-only">Motion mapping</legend></fieldset>
          <label for="pp-shake-action">Shake action<select id="pp-shake-action"><option value="composition">Next composition</option><option value="palette">Next palette</option><option value="randomize">Randomize</option><option value="off">Disabled</option></select></label>
          <button id="pp-default-map">Reset mapping</button>
          <output id="pp-neutral" class="pp-help" aria-live="off">Neutral R 0.0° / P 0.0°</output>
        </details>
      </div>
    </details>

    <details id="pp-recording" class="pp-section">
      <summary><span>Record &amp; replay</span><span id="pp-record-summary" class="pp-summary-note">Motion only</span></summary>
      <div class="pp-detail-body">
        <p class="pp-help">Record raw motion with its calibration. Source or mapping changes end the take. Palette and composition edits are not recorded.</p>
        <div class="pp-row">
          <button id="pp-record" aria-pressed="false">Record</button>
          <button id="pp-play-take" disabled>Play take</button>
          <button id="pp-export" disabled>Export motion</button>
          <button id="pp-replay">Replay file</button>
          <input id="pp-file" type="file" accept=".json,application/json" aria-label="Open motion recording" hidden>
        </div>
        <p id="pp-take-info" class="pp-help" aria-live="off">Up to ten minutes or 18,000 samples per take.</p>
        <div id="pp-playback" hidden>
          <label for="pp-seek">Playback position <output id="pp-time" for="pp-seek" aria-live="off">0:00.0 / 0:00.0</output><input id="pp-seek" type="range" min="0" max="1" step="1" value="0"></label>
          <div class="pp-row pp-playback-actions">
            <button id="pp-play" aria-pressed="false">Play</button><button id="pp-stop">Rewind</button>
            <label class="pp-check" for="pp-loop"><input id="pp-loop" type="checkbox"> Loop</label>
            <label class="pp-rate-label" for="pp-rate">Speed<select id="pp-rate"><option value="0.25">¼×</option><option value="0.5">½×</option><option value="1" selected>1×</option><option value="2">2×</option></select></label>
          </div>
          <p class="pp-help">Replay uses its recorded mapping. Pause and finish return motion to neutral. Choose Simulator to leave replay.</p>
        </div>
      </div>
    </details>

    <details id="pp-presets" class="pp-section">
      <summary><span>My presets</span><span id="pp-preset-count" class="pp-summary-note">0 saved</span></summary>
      <div class="pp-detail-body">
        <p class="pp-help">Save composition, field controls, mapping and companion mode. PlasmaTerm palettes stay in its palette editor.</p>
        <p class="pp-help">File imports use an ordinary browser. Native ASCIIomium exports need --downloads DIR; check its completion notice and file path before reloading.</p>
        <p id="pp-library-note" class="pp-storage-note" hidden></p>
        <label for="pp-preset-name">Preset name<input id="pp-preset-name" type="text" maxlength="64" autocomplete="off" placeholder="Name this setup"></label>
        <div class="pp-row"><button id="pp-save-new">Save new</button><button id="pp-replace-preset" disabled>Replace selected</button></div>
        <label for="pp-saved"><span id="pp-library-label">Saved on this browser</span><select id="pp-saved" aria-describedby="pp-library-note"><option value="">Choose a saved preset</option></select></label>
        <div class="pp-row"><button id="pp-load-preset" disabled>Load</button><button id="pp-delete-preset" disabled>Delete</button><button id="pp-undo-delete" aria-describedby="pp-deleted-info" hidden>Undo delete</button><button id="pp-export-deleted" aria-describedby="pp-deleted-info" hidden>Export deleted preset</button></div>
        <p id="pp-deleted-info" class="pp-help" hidden></p>
        <div class="pp-row"><button id="pp-export-preset">Export preset</button><button id="pp-import-preset">Import preset</button><input id="pp-preset-file" type="file" accept=".json,application/json" aria-label="Open studio preset" hidden></div>
      </div>
    </details>

    <details id="pp-companion" class="pp-section" open>
      <summary><span>Matrix companion</span><span class="pp-summary-note">8 × 8</span></summary>
      <div class="pp-detail-body">
        <div class="pp-preview">
          <figure><canvas id="pp-led" width="8" height="8" role="img" aria-label="Logical 8 by 8 source colour preview"></canvas><figcaption>Logical source</figcaption></figure>
          <div class="pp-preview-controls">
            <label class="pp-sr-only" for="pp-led-mode">Matrix companion mode</label>
            <select id="pp-led-mode"><option value="live">Live terminal mirror</option><option value="motion">Motion field</option><option value="palette">Palette animation</option><option value="status">Connection status</option></select>
            <p id="pp-led-source" class="pp-help" aria-live="off">Waiting for a terminal frame</p>
            <p id="pp-runtime-info" class="pp-help" aria-live="off"></p>
          </div>
        </div>
        <details id="pp-matrix-setup" class="pp-nested">
          <summary>Board layout &amp; light test</summary>
          <p class="pp-help">Layout stays on this browser, separate from creative presets. Confirm orientation on your own board; the preview cannot establish physical wiring.</p>
          <div class="pp-preview">
            <figure><canvas id="pp-wire" width="8" height="8" role="img" aria-label="Wire order preview, indexes zero to sixty-three"></canvas><figcaption>Wire order</figcaption></figure>
            <div class="pp-preview-controls">
              <label for="pp-rotation">Clockwise rotation<select id="pp-rotation"><option value="0">0°</option><option value="90">90°</option><option value="180">180°</option><option value="270">270°</option></select></label>
              <label class="pp-check" for="pp-mirror-x"><input id="pp-mirror-x" type="checkbox"> Mirror horizontally</label>
              <label class="pp-check" for="pp-mirror-y"><input id="pp-mirror-y" type="checkbox"> Mirror vertically</label>
            </div>
          </div>
          <label class="pp-check" for="pp-serpentine"><input id="pp-serpentine" type="checkbox"> Reverse every other wire row</label>
          <button id="pp-reset-layout">Reset board layout</button>
          <label for="pp-test-pattern">Test pattern<select id="pp-test-pattern"></select></label>
          <label id="pp-test-index-label" for="pp-test-index"><span id="pp-test-index-name">Pixel index</span> <output id="pp-test-index-o" for="pp-test-index">0</output><input id="pp-test-index" type="range" min="0" max="63" step="1" value="0"></label>
          <div class="pp-row"><button id="pp-test-start">Start 5 s test</button><button id="pp-test-stop" disabled>Stop test</button></div>
          <p id="pp-test-state" class="pp-help" aria-live="off">Preview only until a device is connected and sending fresh motion. Brightness limits stay unchanged.</p>
        </details>
      </div>
    </details>
    <details id="pp-diagnostics" class="pp-section">
      <summary><span>Diagnostics</span><span class="pp-summary-note">Measured on this host</span></summary>
      <div class="pp-detail-body">
        <p id="pp-measure-window" class="pp-help" aria-live="off">Collecting a display measurement window…</p>
        <dl class="pp-diagnostic-values" aria-live="off">
          <dt>Generated frames</dt><dd id="pp-diag-generated">—</dd>
          <dt>Presented frames</dt><dd id="pp-diag-presented">—</dd>
          <dt>Compute · worker mean</dt><dd id="pp-diag-compute">—</dd>
          <dt>Terminal write · latest</dt><dd id="pp-diag-write">—</dd>
          <dt>Received / presented / dropped</dt><dd id="pp-diag-frames">—</dd>
          <dt>Worker coalesced</dt><dd id="pp-diag-coalesced">—</dd>
          <dt>Device sample age / rate</dt><dd id="pp-diag-age">—</dd>
          <dt>Valid / invalid / stale records</dt><dd id="pp-diag-records">—</dd>
          <dt>LED sent / replaced</dt><dd id="pp-diag-led">—</dd>
          <dt>Control / sampling errors</dt><dd id="pp-diag-errors">—</dd>
          <dt>Motion leases expired</dt><dd id="pp-diag-expired">—</dd>
        </dl>
        <p id="pp-diag-last-error" class="pp-help" aria-live="off">No errors reported.</p>
        <p id="pp-diag-previous" class="pp-help" aria-live="off" hidden></p>
        <p id="pp-diag-source" class="pp-help pp-hash">Open diagnostics to read the local source manifest.</p>
        <div class="pp-row"><button id="pp-restart-metrics">Restart measurement</button><button id="pp-export-diagnostics">Export report</button></div>
        <p class="pp-help">Frame and device rates use actual observations. The downloaded JSON contains this browser’s measurements and setup; it does not establish physical board acceptance.</p>
      </div>
    </details>
    <p id="pp-storage-note" class="pp-storage-note" hidden>Local saving is unavailable. Export presets and motion, then confirm the completed files before leaving this page.</p>
  </div>
  <footer class="pp-statusbar"><span id="pp-status" role="status" aria-live="polite" aria-atomic="true">Simulator ready. Renderer starting…</span></footer>
`;
document.body.append(root);
document.body.classList.add('pocket-studio-layout');
document.title = 'PocketPlasma · Motion colour studio';
// The staged donor opts out of browser zoom. Restore the standard accessible
// viewport in this adapter without changing the pinned upstream snapshot.
document.querySelector('meta[name="viewport"]')?.setAttribute('content', 'width=device-width, initial-scale=1, viewport-fit=cover');
const $ = id => root.querySelector('#' + id);
new ResizeObserver(() => {
  const body = $('pp-body'), focused = document.activeElement;
  if (!body.contains(focused)) return;
  const bounds = body.getBoundingClientRect(), control = focused.getBoundingClientRect();
  if (!bounds.height || !control.height) return;
  // Resize or a wrapping status message can shrink the scroll area without
  // changing focus. Keep that existing control visible; never move focus.
  if (control.top < bounds.top + 4) body.scrollTop += control.top - bounds.top - 4;
  else if (control.bottom > bounds.bottom - 4) body.scrollTop += control.bottom - bounds.bottom + 4;
}).observe($('pp-body'));
const roll = $('pp-roll'), pitch = $('pp-pitch'), twist = $('pp-twist');
const sliders = [roll, pitch, twist];
const storage = availableStorage(window), library = new PresetLibrary(storage);
const companion = new MatrixCompanion(storage);
const measurement = new MeasurementWindow();
let preset = loadPreset(storage), mode = 'sim', device = null, generation = 0, importGeneration = 0;
let mapper = new MotionMapper(preset.mapping), raw = zeroSample();
let stale = false, hasSample = false, lastSample = 0, lastSim = 0, lastLed = 0, lastUi = 0, lastReplayMove = 0;
let lastTick = 0, demoTime = 0, seq = 0, count = 0, lastMotion = mapper.idle(), ledSource = 'procedural fallback';
let lastRgb = null, applied = '', replay = null, captured = null, deletedPreset = null;
let connectionState = 'idle', suspended = document.hidden, captureBusy = false, recordingOpen = false;
let statusMessage = '', replaySkipped = 0, storageAvailable = Boolean(storage);
let stageActive = false, collapsedBeforeStage = false, stageReturnFocus = null;
let stageOnLoad = new URLSearchParams(location.search).get('stage') === '1';
let runtimeWasReady = false;
let diagnosticData = null, lastMeasurement = 0, provenance = null, provenancePromise = null;
let diagnosticExportBusy = false;
let connectionReason = '', previousConnection = null;
let rendererState = {state: 'starting', error: null};
const recording = new MotionRecording();
const plasma = () => window.__pocketPlasmaBridge;
const hardwareMode = () => mode === 'usb' || mode === 'bridge';
const idleMotion = () => ({x: 0, y: 0, twist: 0, magnitude: 0});
function zeroSample() { return {roll: 0, pitch: 0, yawRate: 0, boot: false, touch: 0, shake: false}; }
function status(message) {
  const text = String(message).slice(0, 240);
  if (text !== statusMessage) { statusMessage = text; $('pp-status').textContent = text; }
}
function setActionBusy(button, busy) {
  // Keep asynchronous actions in the tab order while rejecting repeat clicks.
  // Native disabled would drop keyboard focus to the document body.
  button.setAttribute('aria-disabled', String(busy));
  button.setAttribute('aria-busy', String(busy));
}
function persist() {
  storageAvailable = savePreset(storage, preset);
  updateStorageNote();
}
function updateStorageNote() {
  $('pp-storage-note').hidden = storageAvailable && companion.persisted;
  const note = $('pp-library-note');
  note.hidden = library.persisted;
  const reason = {
    conflict: 'The saved preset library changed elsewhere.',
    invalid: 'The saved preset library could not be loaded because its data is invalid.',
    unavailable: 'The saved preset library could not be read.',
    'write-failed': 'Browser storage did not accept the preset library update.',
  }[library.storageIssue] ?? 'The preset library is not saved.';
  note.textContent = library.persisted ? '' : reason
    + ' Changes here are kept only in this tab. Export the current setup and any motion take first (stop recording before Export motion).'
    + ' Then select each local preset, choose Load, and Export preset.'
    + ' Use Export deleted preset for a retained deletion. Confirm each completed file before reloading to read the stored library.';
}
function move(motion) {
  lastMotion = suspended ? idleMotion() : {...motion};
  plasma()?.motion(lastMotion);
}
function command(name) {
  if (!plasma()?.command(name)) status(rendererState.state === 'failed'
    ? 'This control needs the renderer. Open diagnostics for the loading error; your motion take and presets are still available.'
    : 'The renderer is still starting. Try that control again in a moment.');
}
function finishRecording(message = '') {
  if (!recordingOpen) return;
  const take = recording.stop(); recordingOpen = false;
  if (take.frames.length) captured = take;
  updateMode();
  status(take.frames.length ? message || `Recorded ${take.frames.length} samples. Play or export this take.`
    : captured ? 'No new motion samples were recorded. The previous take is still available.' : 'No motion samples were recorded.');
}
function setComposition(id, reset = false) {
  if (!Number.isInteger(id) || !COMPOSITIONS[id]) return;
  if (reset) finishRecording('Take saved before the composition mapping changed.');
  preset = {...preset, composition: id, mapping: reset ? {...COMPOSITIONS[id].mapping} : preset.mapping};
  mapper.configure(preset.mapping); syncControls(); persist(); applied = '';
}
function shake() {
  if (preset.shake === 'composition') setComposition((preset.composition + 1) % COMPOSITIONS.length, true);
  else if (preset.shake === 'palette') command('next');
  else if (preset.shake === 'randomize') command('randomize');
}
function applyGestures(result) {
  if (result.shake) shake();
  if (result.previous) command('previous');
  if (result.next) command('next');
  if (result.recenter) status('Neutral orientation captured.');
}
function showNeutral(neutral = mapper.neutral) {
  $('pp-neutral').textContent = `Neutral R ${neutral.roll.toFixed(1)}° / P ${neutral.pitch.toFixed(1)}°`;
}
function onSample(frame, now) {
  if (suspended) return;
  raw = frame; lastSample = now; hasSample = true; stale = false;
  recording.capture(frame, now);
  const result = mapper.update(frame, now);
  move(result.motion); applyGestures(result); showNeutral();
  if (hardwareMode()) count++;
}
function resetInput() {
  hasSample = false; stale = hardwareMode(); lastSample = 0; count = 0; lastRgb = null; raw = zeroSample();
  mapper = new MotionMapper(preset.mapping); move(mapper.idle()); showNeutral();
}
function onFrame(frame) {
  if (frame.type === 'hello') {
    stopMatrixTest('Light test stopped because the device announced a fresh session.');
    finishRecording('The device restarted. The current take was saved.');
    resetInput(); status(`Connected: ${frame.device}. Waiting for fresh motion.`); updateMode();
  } else if (frame.type === 'imu' && !suspended) {
    const wasWaiting = !hasSample || stale;
    onSample(frame, performance.now());
    if (wasWaiting) { status('Live device motion received.'); updateMode(); }
  }
}
function onDeviceState(state) {
  connectionState = state.state;
  connectionReason = String(state.reason ?? '').slice(0, 240);
  if (['closed', 'disconnected', 'error', 'failed'].includes(state.state)) {
    stopMatrixTest('Light test stopped because the device disconnected.');
    finishRecording('Connection ended. The current take was saved.');
    hasSample = false; stale = true; move(mapper.idle()); device?.clearPending?.();
  }
  updateMode();
}
function callbacks(token) {
  return [
    frame => { if (token === generation) onFrame(frame); },
    message => { if (token === generation) status(message); },
    {onState: state => { if (token === generation) onDeviceState(state); }},
  ];
}
function release() {
  stopMatrixTest('Light test stopped before changing motion source.');
  finishRecording('Take saved before changing motion source.');
  const old = device; device = null; generation++; replay = null; connectionState = 'idle';
  old?.clearPending?.();
  if (old) {
    previousConnection = {source: mode, releasedAt: new Date().toISOString(),
      reason: connectionReason || 'Motion source changed', stats: {...old.stats}};
    previousConnection.stats.lastError = String(previousConnection.stats.lastError ?? '').slice(0, 240);
  }
  connectionReason = '';
  if (old) void old.disconnect().catch(() => {});
  resetInput();
}
function simulate() {
  release(); mode = 'sim'; resetInput();
  demoTime = 0; $('pp-demo').value = 'manual';
  for (const slider of sliders) slider.value = '0';
  updateSliderLabels(); updateMode(); syncControls();
  status('Simulator ready. Move the sliders or choose a motion path.');
}
async function connectUsb() {
  if (!WebSerialTransport.supported()) { status('Web Serial is unavailable here. Use the simulator or the opt-in local bridge.'); return; }
  release(); mode = 'usb'; connectionState = 'connecting'; resetInput(); updateMode();
  const token = generation, candidate = new WebSerialTransport(...callbacks(token)); device = candidate;
  try {
    // The explicit click reaches requestPort before the first await.
    await candidate.connect();
    if (token !== generation) await candidate.disconnect();
  } catch (error) {
    if (token === generation) {
      const message = 'USB: ' + error.message;
      connectionReason = message.slice(0, 240); simulate(); status(message);
    }
  }
}
async function connectBridge() {
  release(); mode = 'bridge'; connectionState = 'connecting'; resetInput(); updateMode();
  const token = generation, candidate = new LocalBridgeTransport(...callbacks(token)); device = candidate;
  try {
    await candidate.connect();
    if (token !== generation) await candidate.disconnect();
  } catch (error) {
    if (token === generation) {
      const message = 'Bridge: ' + error.message;
      connectionReason = message.slice(0, 240); simulate(); status(message);
    }
  }
}
function updateMode() {
  const source = mode === 'sim' ? 'Simulator' : mode === 'usb' ? 'USB device' : mode === 'bridge' ? 'Local bridge' : 'Motion replay';
  root.dataset.mode = mode; root.dataset.connection = connectionState;
  $('pp-mode').textContent = suspended ? 'PAUSED' : mode.toUpperCase();
  $('pp-source-label').textContent = source;
  $('pp-simulator').hidden = mode !== 'sim'; $('pp-simulator').disabled = suspended;
  $('pp-sim').setAttribute('aria-pressed', String(mode === 'sim'));
  $('pp-usb').setAttribute('aria-pressed', String(mode === 'usb'));
  $('pp-bridge').setAttribute('aria-pressed', String(mode === 'bridge'));
  $('pp-usb').disabled = !WebSerialTransport.supported();
  $('pp-usb').title = $('pp-usb').disabled ? 'Web Serial is unavailable in this browser or context. The simulator and local bridge remain available.' : 'Choose a USB CDC device';
  $('pp-usb').textContent = mode === 'usb' ? 'Reconnect USB' : 'Connect USB';
  $('pp-bridge').textContent = mode === 'bridge' ? 'Reconnect bridge' : 'Local bridge';
  $('pp-source-help').textContent = suspended ? 'Motion is neutral while this page is inactive.'
    : mode === 'sim' ? 'No hardware needed. Move the sliders or choose a motion path.'
      + (WebSerialTransport.supported() ? '' : ' USB selection is unavailable in this browser; the local bridge remains available.')
    : mode === 'replay' ? 'Replaying a motion file with its recorded calibration. No hardware output.'
    : mode === 'bridge' ? 'Opt-in bridge at 127.0.0.1:8765. Fresh device samples are required for LED output.'
    : 'USB CDC device selected explicitly. Fresh motion is required for LED output.';
  $('pp-mapping').disabled = mode === 'replay';
  $('pp-default-map').disabled = mode === 'replay';
  $('pp-center').disabled = suspended || mode === 'replay' || (hardwareMode() && (!hasSample || stale));
  $('pp-mapping-help').textContent = mode === 'replay' ? 'The controls below show this recording’s mapping. Return to Simulator to edit calibration.'
    : 'Gyro Z is a turn rate. Re-centre captures your current roll and pitch.';
  $('pp-record').disabled = !recordingOpen && (suspended || mode === 'replay' || (hardwareMode() && (!hasSample || stale)));
  $('pp-record').textContent = recordingOpen ? 'Stop recording' : 'Record';
  $('pp-record').setAttribute('aria-pressed', String(recordingOpen));
  $('pp-export').disabled = !captured || recordingOpen;
  $('pp-play-take').disabled = !captured || recordingOpen;
  $('pp-playback').hidden = !replay;
  syncMatrixTestControls();
  if (replay) syncReplayControls();
  if (!recordingOpen) {
    $('pp-record-summary').textContent = captured ? `${formatDuration(captured.frames.at(-1).ms)} saved take` : 'Motion only';
    $('pp-take-info').textContent = captured ? `${captured.frames.length} samples · ${formatDuration(captured.frames.at(-1).ms)}. Export this take and confirm the completed file before leaving the page.` : 'Up to ten minutes or 18,000 samples per take.';
  }
}

const mapFields = [
  ['deadzone', 'Dead zone °', 0, 15, 1], ['range', 'Tilt range °', 20, 90, 1],
  ['smoothing', 'Smoothing ms', 20, 500, 10], ['curve', 'Response curve', .5, 3, .1],
  ['roll', 'Roll gain', -2, 2, .1], ['pitch', 'Pitch gain', -2, 2, .1], ['twist', 'Twist gain', -2, 2, .1],
];
for (const composition of COMPOSITIONS) {
  const option = document.createElement('option'); option.value = composition.id; option.textContent = composition.name;
  $('pp-composition').append(option);
}
for (const [value, label] of Object.entries(DEMO_PATTERNS)) {
  const option = document.createElement('option'); option.value = value; option.textContent = label; $('pp-demo').append(option);
}
for (const [key, name, min, max, step] of mapFields) {
  const label = document.createElement('label'), input = document.createElement('input'), output = document.createElement('output');
  input.id = 'pp-map-' + key; input.type = 'range'; input.min = min; input.max = max; input.step = step;
  output.id = 'pp-value-' + key; output.htmlFor = input.id; label.htmlFor = input.id;
  label.append(name + ' ', output, input); $('pp-mapping').append(label);
  input.addEventListener('input', () => {
    finishRecording('Take saved before changing the mapping.');
    preset = {...preset, mapping: validateMapping({...preset.mapping, [key]: Number(input.value)})};
    mapper.configure(preset.mapping); output.value = input.value; persist();
  });
}
function syncControls() {
  const composition = COMPOSITIONS[preset.composition];
  root.style.setProperty('--pp-accent', composition.accent);
  $('pp-composition').value = String(preset.composition); $('pp-description').textContent = composition.description;
  $('pp-intensity').value = preset.intensity; $('pp-scale').value = preset.scale;
  $('pp-intensity-o').value = preset.intensity.toFixed(2) + '×'; $('pp-scale-o').value = preset.scale.toFixed(2) + '×';
  $('pp-led-mode').value = preset.led; $('pp-shake-action').value = preset.shake;
  const mapping = replay?.recording.mapping ?? preset.mapping;
  for (const [key] of mapFields) { $('pp-map-' + key).value = mapping[key]; $('pp-value-' + key).value = mapping[key]; }
}
function updateSliderLabels() {
  for (const [id, slider] of [['pp-roll', roll], ['pp-pitch', pitch], ['pp-twist', twist]]) {
    $(id + '-o').textContent = Math.round(Number(slider.value)) + (slider === twist ? '°/s' : '°');
  }
}
$('pp-composition').addEventListener('change', () => setComposition(Number($('pp-composition').value), true));
$('pp-comp-prev').addEventListener('click', () => setComposition((preset.composition + COMPOSITIONS.length - 1) % COMPOSITIONS.length, true));
$('pp-comp-next').addEventListener('click', () => setComposition((preset.composition + 1) % COMPOSITIONS.length, true));
for (const [key, id] of [['intensity', 'pp-intensity'], ['scale', 'pp-scale']]) {
  $(id).addEventListener('input', () => {
    preset = {...preset, [key]: Number($(id).value)}; $(id + '-o').value = preset[key].toFixed(2) + '×'; persist(); applied = '';
  });
}
$('pp-led-mode').addEventListener('change', () => { stopMatrixTest(); preset = {...preset, led: $('pp-led-mode').value}; lastRgb = null; persist(); });
$('pp-shake-action').addEventListener('change', () => { preset = {...preset, shake: $('pp-shake-action').value}; persist(); });
$('pp-default-map').addEventListener('click', () => { setComposition(preset.composition, true); status('Composition mapping restored.'); });
$('pp-usb').addEventListener('click', () => { void connectUsb(); });
$('pp-bridge').addEventListener('click', () => { void connectBridge(); });
$('pp-sim').addEventListener('click', simulate);
$('pp-center').addEventListener('click', () => {
  finishRecording('Take saved before re-centring.');
  mapper.center(raw);
  // center() already clears the filter. Keep held BOOT/touch/shake latches so
  // calibration cannot turn a continuing physical hold into another gesture.
  move(idleMotion()); showNeutral(); status('Neutral orientation captured.');
});
$('pp-prev').addEventListener('click', () => command('previous'));
$('pp-next').addEventListener('click', () => command('next'));
$('pp-shake').addEventListener('click', shake);
$('pp-demo').addEventListener('change', () => { demoTime = 0; status($('pp-demo').value === 'manual' ? 'Manual sliders ready.' : 'Simulated ' + DEMO_PATTERNS[$('pp-demo').value].toLowerCase() + '. Move a slider to return to manual.'); });
$('pp-demo-speed').addEventListener('input', () => { $('pp-demo-speed-o').value = $('pp-demo-speed').value + '×'; });
for (const slider of sliders) slider.addEventListener('input', () => { $('pp-demo').value = 'manual'; updateSliderLabels(); });
$('pp-stage').addEventListener('click', () => {
  stageOnLoad = false;
  document.querySelector('#visual-mode')?.click();
  syncStageButton();
});
function syncStageButton() {
  const active = document.querySelector('#visual-mode')?.getAttribute('aria-pressed') === 'true';
  if (active !== stageActive) {
    const focused = document.activeElement, exitFocused = focused === $('pp-stage-exit');
    stageActive = active; document.body.classList.toggle('pocket-stage-active', active);
    $('pp-stage-exit').hidden = !active;
    if (active) {
      stageReturnFocus = focused;
      collapsedBeforeStage = root.classList.contains('collapsed'); setCollapsed(true);
    } else {
      setCollapsed(collapsedBeforeStage);
      if (exitFocused) {
        const target = stageReturnFocus?.isConnected && stageReturnFocus.tabIndex >= 0
          && !stageReturnFocus.disabled && stageReturnFocus.getClientRects().length
          ? stageReturnFocus : root.classList.contains('collapsed') ? $('pp-collapse') : $('pp-stage');
        target.focus();
      }
      stageReturnFocus = null;
    }
  }
  $('pp-stage').setAttribute('aria-pressed', String(active)); $('pp-stage').textContent = active ? 'Leave stage' : 'Stage view';
}
$('pp-stage-exit').addEventListener('click', () => { stageOnLoad = false; document.querySelector('#visual-mode')?.click(); syncStageButton(); });
$('pp-fit').addEventListener('click', () => {
  const fitted = document.body.classList.toggle('pocket-studio-layout');
  $('pp-fit').setAttribute('aria-pressed', String(fitted)); $('pp-fit').textContent = fitted ? 'Free windows' : 'Fit workspace';
  fitWorkspace();
  status(fitted ? 'Renderer fitted beside the studio. Donor controls remain available.' : 'Free window layout. Move and resize the PlasmaTerm windows.');
});
$('pp-palette').addEventListener('click', () => document.querySelector('#restore-lut')?.click());
for (const [restoreId, dockId, panelId] of [
  ['restore-controls', 'dock-controls', 'controls-window'],
  ['restore-energy', 'dock-energy', 'energy-panel'],
  ['restore-lut', 'dock-lut', 'lut-window'],
]) {
  const restore = document.getElementById(restoreId), dock = document.getElementById(dockId);
  const panel = document.getElementById(panelId);
  restore?.addEventListener('click', () => {
    setCollapsed(true);
    // The donor's own listener may run after ours; wait until it has made the
    // panel visible before fitting it and moving focus out of the hidden
    // restore button. Tab then reaches that panel's existing controls.
    requestAnimationFrame(() => {
      fitWorkspace();
      if (panel?.getClientRects().length && dock?.getClientRects().length) dock.focus();
    });
  });
  dock?.addEventListener('click', () => {
    requestAnimationFrame(() => {
      if (!panel?.getClientRects().length && restore?.getClientRects().length) restore.focus();
    });
  });
}
function setCollapsed(collapsed) {
  const focusWasInside = $('pp-body').contains(document.activeElement);
  root.classList.toggle('collapsed', collapsed);
  document.body.classList.toggle('pocket-studio-collapsed', collapsed);
  $('pp-collapse').textContent = collapsed ? '+' : '−';
  $('pp-collapse').setAttribute('aria-expanded', String(!collapsed));
  $('pp-collapse').setAttribute('aria-label', collapsed ? 'Expand studio' : 'Collapse studio');
  if (collapsed && focusWasInside) (stageActive ? $('pp-stage-exit') : $('pp-collapse')).focus();
  if (!stageActive) fitWorkspace();
}
$('pp-collapse').addEventListener('click', () => setCollapsed(!root.classList.contains('collapsed')));
function fitWorkspace() {
  if (plasma()?.fitWorkspace) plasma().fitWorkspace();
  else window.dispatchEvent(new Event('resize'));
}
$('pp-shot').addEventListener('click', async () => {
  if (captureBusy) return;
  captureBusy = true; setActionBusy($('pp-shot'), true);
  try {
    const bridge = plasma();
    const frame = bridge?.captureAsync ? await bridge.captureAsync() : bridge?.capture();
    if (!frame) {
      status(rendererState.state === 'failed' ? 'PNG capture needs the renderer. You can still export motion, presets and diagnostics.'
        : 'Waiting for a complete terminal frame. Try capture again after the renderer starts.');
      return;
    }
    const source = document.createElement('canvas'); source.width = frame.width; source.height = frame.height;
    const context = source.getContext('2d'), pixels = context.createImageData(frame.width, frame.height);
    for (let i = 0; i < frame.width * frame.height; i++) {
      pixels.data[i * 4] = frame.rgb[i * 3]; pixels.data[i * 4 + 1] = frame.rgb[i * 3 + 1];
      pixels.data[i * 4 + 2] = frame.rgb[i * 3 + 2]; pixels.data[i * 4 + 3] = 255;
    }
    context.putImageData(pixels, 0, 0);
    const canvas = document.createElement('canvas'); canvas.width = frame.width * 4; canvas.height = frame.height * 4;
    const ctx = canvas.getContext('2d'); ctx.imageSmoothingEnabled = false; ctx.drawImage(source, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise(resolve => canvas.toBlob(resolve));
    if (!blob) throw new Error('PNG encoding failed');
    download(fileName(COMPOSITIONS[preset.composition].name) + '.png', blob);
    status(`PNG export requested: ${canvas.width} × ${canvas.height} pixels (${frame.width} × ${frame.height} terminal cells). Confirm the completed file before reloading.`);
  } catch (error) { status('Capture: ' + error.message); }
  finally { captureBusy = false; setActionBusy($('pp-shot'), false); }
});
function fileName(name) { return 'pocket-' + name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 60); }

function syncLibrary(selected = $('pp-saved').value) {
  const focused = document.activeElement;
  const select = $('pp-saved'); select.replaceChildren();
  const placeholder = document.createElement('option'); placeholder.value = ''; placeholder.textContent = library.entries.length ? 'Choose a preset' : 'No presets in this tab'; select.append(placeholder);
  for (const entry of library.entries) {
    const option = document.createElement('option'); option.value = entry.id; option.textContent = entry.name; select.append(option);
  }
  select.value = selected;
  if (!select.value) select.value = '';
  const hasSelection = Boolean(select.value);
  for (const id of ['pp-load-preset', 'pp-delete-preset', 'pp-replace-preset']) $(id).disabled = !hasSelection;
  $('pp-preset-count').textContent = `${library.entries.length} ${library.persisted ? 'saved' : 'in this tab'}`;
  $('pp-library-label').textContent = library.persisted ? 'Saved on this browser' : 'Presets in this tab';
  const full = library.entries.length >= MAX_PRESETS;
  $('pp-undo-delete').hidden = $('pp-export-deleted').hidden = $('pp-deleted-info').hidden = !deletedPreset;
  $('pp-undo-delete').disabled = !deletedPreset || full;
  if (deletedPreset) {
    $('pp-deleted-info').textContent = full
      ? `The library is full (${MAX_PRESETS} presets). Export “${deletedPreset.name}” and confirm the file before deleting another preset; Undo needs a free slot.`
      : `Deleted “${deletedPreset.name}” is available for Undo or export until the next deletion.`;
    $('pp-export-deleted').setAttribute('aria-label', `Export deleted preset: ${deletedPreset.name}`);
    if (full && focused === $('pp-undo-delete')) $('pp-export-deleted').focus();
  } else if ([ $('pp-undo-delete'), $('pp-export-deleted') ].includes(focused)) $('pp-saved').focus();
  updateStorageNote();
}
function applyPreset(value) {
  const next = validatePreset(value);
  // An explicit accepted setup replaces the intent of any older file read.
  // Invalidate both preset and motion imports before publishing that setup.
  importGeneration++;
  stopMatrixTest();
  finishRecording('Take saved before loading a preset.');
  if (mode === 'replay') simulate();
  preset = next; mapper.configure(preset.mapping); applied = ''; lastRgb = null;
  syncControls(); persist();
}
$('pp-saved').addEventListener('change', () => {
  const entry = library.entries.find(item => item.id === $('pp-saved').value);
  if (entry) $('pp-preset-name').value = entry.name;
  syncLibrary();
});
function saveNamed(replace = false) {
  try {
    const entry = library.save($('pp-preset-name').value || COMPOSITIONS[preset.composition].name, preset, replace ? {id: $('pp-saved').value} : {});
    $('pp-preset-name').value = entry.name; syncLibrary(entry.id);
    status(library.persisted ? `Saved “${entry.name}” on this browser.` : `“${entry.name}” is kept for this session only. See the preset storage note before reloading.`);
  } catch (error) { status(error.message); }
}
$('pp-save-new').addEventListener('click', () => saveNamed());
$('pp-replace-preset').addEventListener('click', () => saveNamed(true));
$('pp-preset-name').addEventListener('keydown', event => { if (event.key === 'Enter') { event.preventDefault(); saveNamed(); } });
$('pp-load-preset').addEventListener('click', () => {
  const entry = library.entries.find(item => item.id === $('pp-saved').value);
  if (entry) { applyPreset(entry.preset); status(`Loaded “${entry.name}”.`); }
});
$('pp-delete-preset').addEventListener('click', () => {
  const refocus = document.activeElement === $('pp-delete-preset');
  deletedPreset = library.remove($('pp-saved').value);
  syncLibrary('');
  if (deletedPreset) {
    if (refocus) $('pp-undo-delete').focus();
    status((library.persisted ? `Deleted “${deletedPreset.name}”.` : `Removed “${deletedPreset.name}” from this tab only.`)
      + ' Use Undo delete or Export deleted preset.');
  }
});
$('pp-undo-delete').addEventListener('click', () => {
  if (!deletedPreset) return;
  const refocus = document.activeElement === $('pp-undo-delete');
  try {
    library.restore(deletedPreset); const entry = deletedPreset; deletedPreset = null; syncLibrary(entry.id);
    if (refocus) $('pp-saved').focus();
    status(library.persisted ? `Restored “${entry.name}”.` : `Restored “${entry.name}” for this session only. Load, export and confirm the file before reloading.`);
  } catch (error) { status(error.message); }
});
function exportPresetFile(name, value) {
  const file = presetFile(name, value);
  download(fileName(file.name) + '-preset.json', new Blob([JSON.stringify(file, null, 2)], {type: 'application/json'}));
}
$('pp-export-deleted').addEventListener('click', () => {
  if (!deletedPreset) return;
  try {
    exportPresetFile(deletedPreset.name, deletedPreset.preset);
    status('Deleted preset export requested. Confirm the completed file before reloading. Reimport it in an ordinary browser.');
  } catch (error) { status(error.message); }
});
$('pp-export-preset').addEventListener('click', () => {
  try {
    exportPresetFile($('pp-preset-name').value || COMPOSITIONS[preset.composition].name, preset);
    status('Preset export requested. Confirm the completed file before reloading. Palettes remain in the PlasmaTerm palette editor.');
  } catch (error) { status(error.message); }
});
$('pp-import-preset').addEventListener('click', () => $('pp-preset-file').click());
$('pp-preset-file').addEventListener('change', async () => {
  const token = ++importGeneration, source = generation;
  try {
    const file = $('pp-preset-file').files[0]; if (!file) return;
    if (file.size > MAX_PRESET_BYTES) throw new Error('Preset file is too large');
    const text = await file.text();
    if (token !== importGeneration) return;
    if (source !== generation) { status('Preset import cancelled because the motion source changed.'); return; }
    const next = parsePreset(text);
    applyPreset(next.preset); $('pp-preset-name').value = next.name;
    status(`Loaded “${next.name}” from file. Save new to add it to this browser’s library.`);
  } catch (error) {
    if (token === importGeneration && source === generation) status('Preset: ' + error.message);
  }
  finally { $('pp-preset-file').value = ''; }
});

for (const pattern of COMMISSIONING_PATTERNS) {
  const option = document.createElement('option'); option.value = pattern.id; option.textContent = pattern.label;
  $('pp-test-pattern').append(option);
}
$('pp-test-pattern').value = 'pixel';
function syncMatrixLayout() {
  $('pp-rotation').value = String(companion.layout.rotation);
  $('pp-mirror-x').checked = companion.layout.mirrorX;
  $('pp-mirror-y').checked = companion.layout.mirrorY;
  $('pp-serpentine').checked = companion.layout.serpentine;
}
function syncTestIndex() {
  const pattern = COMMISSIONING_PATTERNS.find(item => item.id === $('pp-test-pattern').value);
  $('pp-test-index').max = pattern.maxIndex;
  $('pp-test-index').value = Math.min(Number($('pp-test-index').value), pattern.maxIndex);
  $('pp-test-index-o').value = $('pp-test-index').value;
  $('pp-test-index-label').hidden = pattern.maxIndex === 0;
  const label = {pixel: 'Pixel index', rows: 'Row index', columns: 'Column index', rgb: 'Channel (R / G / B)', checker: 'Checker parity'}[pattern.id] || 'Index';
  $('pp-test-index-name').textContent = `${label} · 0–${pattern.maxIndex}`;
}
function syncMatrixTestControls(now = performance.now()) {
  const start = $('pp-test-start'), stop = $('pp-test-stop'), focused = document.activeElement;
  start.disabled = suspended || companion.active;
  stop.disabled = !companion.active;
  if (focused === start && start.disabled && !stop.disabled) stop.focus();
  else if (focused === stop && stop.disabled && !start.disabled) start.focus();
  if (companion.test) {
    const sending = Boolean(device && hasSample && !stale && !suspended);
    $('pp-test-state').textContent = `${Math.max(0, (companion.test.deadline - now) / 1000).toFixed(1)} s remaining · ${sending ? 'capped output to the connected device' : 'preview only; no device output'}.`;
  } else {
    $('pp-test-state').textContent = 'Preview only until a device is connected and sending fresh motion. Brightness limits stay unchanged.';
  }
}
function stopMatrixTest(message = '') {
  if (!companion.stop()) return;
  lastRgb = null; syncMatrixTestControls();
  if (message) status(message);
}
function changeMatrixLayout() {
  try {
    stopMatrixTest();
    companion.setLayout({rotation: Number($('pp-rotation').value), mirrorX: $('pp-mirror-x').checked, mirrorY: $('pp-mirror-y').checked, serpentine: $('pp-serpentine').checked});
    lastRgb = null; updateStorageNote();
    status(companion.persisted ? 'Board layout saved on this browser. Use a short light test to verify it.' : 'Board layout changed for this session. Local saving is unavailable.');
  } catch (error) { status('Board layout: ' + error.message); syncMatrixLayout(); }
}
for (const id of ['pp-rotation', 'pp-mirror-x', 'pp-mirror-y', 'pp-serpentine']) $(id).addEventListener('change', changeMatrixLayout);
$('pp-reset-layout').addEventListener('click', () => {
  stopMatrixTest(); companion.setLayout(DEFAULT_MATRIX_LAYOUT); lastRgb = null; syncMatrixLayout(); updateStorageNote();
  status('Board layout reset to row-major, with no rotation or mirroring.');
});
$('pp-test-pattern').addEventListener('change', () => { stopMatrixTest('Pattern changed. Press Start to run a new five-second test.'); syncTestIndex(); });
$('pp-test-index').addEventListener('input', () => { stopMatrixTest('Index changed. Press Start to run a new five-second test.'); syncTestIndex(); });
$('pp-test-start').addEventListener('click', () => {
  if (suspended) return;
  companion.start($('pp-test-pattern').value, Number($('pp-test-index').value), performance.now());
  lastRgb = null; syncMatrixTestControls();
  status(device && hasSample && !stale ? 'Five-second light test started at the existing brightness cap.' : 'Five-second matrix preview started. No device output.');
});
$('pp-test-stop').addEventListener('click', () => stopMatrixTest('Light test stopped. Normal companion mode restored.'));

$('pp-record').addEventListener('click', () => {
  if (recordingOpen) { finishRecording(); return; }
  const now = performance.now();
  recording.start(now, mapper.neutral, mapper.mapping, mapper.snapshot(now)); recordingOpen = true;
  // A newly started take owns the session ahead of an older asynchronous read.
  importGeneration++;
  updateMode(); status('Recording motion. Changing source or mapping ends this take.');
});
$('pp-export').addEventListener('click', () => {
  if (captured) { download('pocket-motion.json', new Blob([JSON.stringify(captured)], {type: 'application/json'})); status('Motion export requested. Confirm the completed file before reloading.'); }
});
function startReplay(data) {
  const timeline = new ReplayTimeline(data, {rate: Number($('pp-rate').value), loop: $('pp-loop').checked});
  release(); mode = 'replay'; resetInput(); replay = timeline; replaySkipped = 0;
  captured = timeline.recording;
  if (!suspended) replay.play(performance.now());
  $('pp-recording').open = true; updateMode(); syncControls(); showNeutral(timeline.recording.neutral);
  status(replay.playing ? 'Motion replay running. Pause, scrub or loop this take without a device.'
    : 'Motion replay loaded and paused. Press Play when the page is active.');
}
$('pp-play-take').addEventListener('click', () => { if (captured) startReplay(captured); });
$('pp-replay').addEventListener('click', () => $('pp-file').click());
$('pp-file').addEventListener('change', async () => {
  const token = ++importGeneration, source = generation;
  try {
    const file = $('pp-file').files[0]; if (!file) return;
    if (file.size > MAX_RECORDING_BYTES) throw new Error('Motion file is too large');
    const text = await file.text();
    if (token !== importGeneration) return;
    if (source !== generation) { status('Replay import cancelled because the motion source changed.'); return; }
    startReplay(parseRecording(text));
  } catch (error) {
    if (token === importGeneration && source === generation) status('Replay: ' + error.message);
  }
  finally { $('pp-file').value = ''; }
});
function syncReplayControls() {
  if (!replay) return;
  $('pp-play').textContent = replay.playing ? 'Pause' : replay.ended ? 'Play again' : 'Play';
  $('pp-play').setAttribute('aria-pressed', String(replay.playing));
  $('pp-play').disabled = suspended;
  $('pp-seek').max = Math.max(1, replay.duration); $('pp-seek').value = replay.position;
  $('pp-seek').disabled = replay.duration === 0;
  $('pp-seek').setAttribute('aria-valuetext', formatDuration(replay.position) + ' of ' + formatDuration(replay.duration));
  $('pp-time').value = formatDuration(replay.position) + ' / ' + formatDuration(replay.duration);
  $('pp-loop').disabled = replay.duration === 0; $('pp-loop').checked = replay.loop;
  $('pp-rate').value = String(replay.rate);
}
function advanceReplay(now) {
  if (!replay) return;
  const wasPlaying = replay.playing, update = replay.update(now); let eventBudget = 4;
  for (const entry of update.frames) {
    raw = entry.sample;
    if (entry.result.shake || entry.result.previous || entry.result.next || entry.result.recenter) {
      if (eventBudget-- > 0) applyGestures(entry.result);
      else replaySkipped++;
    }
    showNeutral(entry.neutral);
  }
  replaySkipped += update.skipped;
  if (wasPlaying && !replay.playing) {
    move(idleMotion()); syncReplayControls(); status('Replay complete. Play again, or choose Simulator to leave replay.');
  }
}
$('pp-play').addEventListener('click', () => {
  if (!replay || suspended) return;
  const now = performance.now();
  if (replay.playing) { advanceReplay(now); replay.pause(now); move(idleMotion()); status('Replay paused. Motion is neutral.'); }
  else { replay.play(now); status('Motion replay running.'); }
  syncReplayControls();
});
$('pp-stop').addEventListener('click', () => {
  if (!replay) return;
  replay.stop(performance.now()); move(idleMotion()); raw = zeroSample(); syncReplayControls(); status('Replay rewound. Press Play to start.');
});
$('pp-seek').addEventListener('input', () => {
  if (!replay) return;
  const entry = replay.seek(Number($('pp-seek').value), performance.now());
  if (entry) { raw = entry.sample; showNeutral(entry.neutral); }
  else showNeutral(replay.recording.neutral);
  move(replay.motion()); syncReplayControls();
});
$('pp-loop').addEventListener('change', () => { if (replay) replay.loop = $('pp-loop').checked; });
$('pp-rate').addEventListener('change', () => {
  if (replay) { advanceReplay(performance.now()); replay.setRate(Number($('pp-rate').value)); }
});

function suspendMotion(reason) {
  if (suspended) return;
  suspended = true; finishRecording('Take saved because the page became inactive.');
  measurement.reset();
  stopMatrixTest();
  if (replay?.playing) replay.pause(performance.now());
  hasSample = false; stale = hardwareMode(); move(mapper.idle()); device?.clearPending?.(); lastTick = 0;
  updateMode(); status(reason + ' Motion is neutral.' + (replay ? ' Replay is paused.' : ''));
}
function resumeMotion() {
  if (document.hidden || !suspended) return;
  suspended = false; lastTick = 0; lastSim = 0; lastLed = 0;
  updateMode(); status(mode === 'replay' ? 'Page active. Press Play to resume the recording.' : hardwareMode() ? 'Page active. Waiting for fresh device motion.' : 'Simulator ready.');
}
window.addEventListener('blur', () => suspendMotion('Page inactive.'));
window.addEventListener('focus', resumeMotion);
document.addEventListener('visibilitychange', () => document.hidden ? suspendMotion('Page hidden.') : resumeMotion());
window.addEventListener('pagehide', () => { suspendMotion('Page left.'); release(); });
window.addEventListener('pageshow', event => { if (event.persisted) { simulate(); resumeMotion(); } });

const countText = value => Number.isSafeInteger(value) && value >= 0 ? value.toLocaleString() : '—';
const numberText = (value, unit) => measuredNumber(value) !== null ? value.toFixed(1) + unit : '—';
function readRendererStatus(runtime = plasma()?.diagnostics?.() ?? {}) {
  const donor = document.getElementById('status');
  return rendererStatus({ready: Boolean(plasma()?.ready), lifecycle: runtime.lifecycle,
    fatalError: runtime.fatalError,
    donorError: donor?.classList.contains('error') && !donor.hidden ? donor.textContent : ''});
}
function syncRendererStatus(runtime) {
  const next = readRendererStatus(runtime);
  if (next.state !== rendererState.state || next.error !== rendererState.error) {
    const previous = rendererState;
    rendererState = next;
    $('pp-renderer-failure').hidden = next.state !== 'failed';
    $('pp-renderer-error').textContent = next.error ?? '';
    if (next.state === 'failed') {
      setCollapsed(false);
      status('Renderer unavailable. Motion controls, recordings and presets are still available.');
    } else if (previous.state === 'failed' && next.state === 'ready') {
      status('Renderer ready. Your motion controls and saved take are unchanged.');
    }
  }
  $('pp-engine').textContent = next.state === 'ready' ? 'Renderer live' : next.state === 'failed' ? 'Renderer unavailable' : 'Starting renderer…';
  $('pp-engine').dataset.ready = String(next.state === 'ready');
  $('pp-engine').dataset.state = next.state;
}
function updateDiagnostics(now, force = false) {
  if (!force && now - lastMeasurement < 250) return diagnosticData;
  lastMeasurement = now;
  const metrics = window.__plasmaMetrics ?? {}, runtime = plasma()?.diagnostics?.() ?? {};
  const transport = device?.stats ?? null, worker = workerMeasurement(metrics.worker);
  const counters = {
    receivedFrames: metrics.receivedFrames, presentedFrames: metrics.presentedFrames,
    droppedFrames: metrics.droppedFrames, coalescedFrames: metrics.worker?.coalescedFrames,
    imuSamples: hardwareMode() ? count : null, validRecords: transport?.received,
    invalidRecords: transport?.invalid, staleRecords: transport?.stale,
    ledSent: transport?.sent, ledReplaced: transport?.replaced,
  };
  let observed = null;
  if (plasma()?.ready && !suspended) observed = measurement.update(counters, now, `${mode}:${generation}`);
  else measurement.reset();
  diagnosticData = {
    browserWindow: observed, workerWindow: worker,
    terminalWriteMs: measuredNumber(metrics.terminalWriteMs),
    dimensions: metrics.dimensions ? {...metrics.dimensions} : null,
    renderer: runtime.renderer ?? null, ledSample: runtime.ledSample ?? null,
    expiredMotionCount: runtime.expiredMotionCount ?? null,
    controlErrors: runtime.controlErrors ?? null, lastControlError: runtime.lastControlError ?? '',
    rendererStatus: readRendererStatus(runtime),
    deviceSampleAgeMs: hardwareMode() && hasSample ? Math.max(0, now - lastSample) : null,
    transport: transport ? {...transport} : null,
    previousConnection,
  };
  if (!$('pp-diagnostics').open) return diagnosticData;
  const windowLabel = observed?.ready ? `Display/input window ${(observed.durationMs / 1000).toFixed(2)} s` : 'Collecting display/input window';
  const workerLabel = worker.durationMs !== null ? `worker interval ${(worker.durationMs / 1000).toFixed(2)} s` : 'waiting for worker interval';
  $('pp-measure-window').textContent = `${windowLabel} · ${workerLabel}.`;
  $('pp-diag-generated').textContent = numberText(worker.producedFps, ' FPS');
  $('pp-diag-presented').textContent = numberText(observed?.rates.presentedFrames, ' FPS');
  $('pp-diag-compute').textContent = numberText(worker.averageComputeMs, ' ms');
  $('pp-diag-write').textContent = numberText(diagnosticData.terminalWriteMs, ' ms');
  $('pp-diag-frames').textContent = [metrics.receivedFrames, metrics.presentedFrames, metrics.droppedFrames].map(countText).join(' / ');
  $('pp-diag-coalesced').textContent = countText(metrics.worker?.coalescedFrames);
  $('pp-diag-age').textContent = hardwareMode()
    ? (diagnosticData.deviceSampleAgeMs === null ? 'Waiting' : Math.round(diagnosticData.deviceSampleAgeMs) + ' ms' + (stale ? ' · stale' : '')) + ' / ' + numberText(observed?.rates.imuSamples, '/s')
    : mode === 'replay' ? 'Replay · no device' : 'Simulator · no device';
  $('pp-diag-records').textContent = [transport?.received, transport?.invalid, transport?.stale].map(countText).join(' / ');
  $('pp-diag-led').textContent = [transport?.sent, transport?.replaced].map(countText).join(' / ');
  $('pp-diag-errors').textContent = [runtime.controlErrors, runtime.ledSample?.errors].map(countText).join(' / ');
  $('pp-diag-expired').textContent = countText(runtime.expiredMotionCount);
  $('pp-diag-last-error').textContent = diagnosticData.rendererStatus.error || runtime.lastControlError || transport?.lastError || 'No errors reported.';
  $('pp-diag-previous').hidden = !previousConnection;
  if (previousConnection) {
    const label = previousConnection.source === 'usb' ? 'USB' : 'bridge';
    $('pp-diag-previous').textContent = `Previous ${label} attempt · ${countText(previousConnection.stats.received)} records · ${countText(previousConnection.stats.sent)} LED frames · ${previousConnection.reason}`;
  }
  const checkout = provenance?.integrationDirty === true ? ' · local changes present'
    : provenance?.integrationDirty === false ? ' · clean checkout' : '';
  $('pp-diag-source').textContent = provenance?.integrationSha
    ? `Integration ${provenance.integrationSha}${checkout} · ${provenance.localAssets ? 'local assets' : 'online assets'}`
    : provenance?.available ? 'The source manifest does not record an integration SHA.'
    : provenance ? 'Source manifest unavailable on this host.' : 'Reading source manifest…';
  return diagnosticData;
}
function readProvenance() {
  if (provenancePromise) return provenancePromise;
  provenancePromise = (async () => {
    const abort = new AbortController(), timer = setTimeout(() => abort.abort(), 2500);
    try {
      const url = new URL('../../POCKETPLASMA_PROVENANCE.json', import.meta.url);
      if (url.origin !== location.origin) throw new Error('Source origin differs');
      const response = await fetch(url, {cache: 'no-store', redirect: 'error', signal: abort.signal});
      if (!response.ok) throw new Error('Source manifest unavailable');
      provenance = parseProvenance(await response.text());
    } catch { provenance = {available: false, integrationSha: null}; }
    finally { clearTimeout(timer); }
    updateDiagnostics(performance.now(), true);
    return provenance;
  })();
  return provenancePromise;
}
$('pp-diagnostics').addEventListener('toggle', () => {
  if ($('pp-diagnostics').open) { updateDiagnostics(performance.now(), true); void readProvenance(); }
});
$('pp-renderer-diagnostics').addEventListener('click', () => {
  $('pp-diagnostics').open = true;
  $('pp-diagnostics').querySelector('summary').focus();
});
$('pp-restart-metrics').addEventListener('click', () => {
  measurement.reset(); updateDiagnostics(performance.now(), true); status('New measurement window started.');
});
$('pp-export-diagnostics').addEventListener('click', async () => {
  if (diagnosticExportBusy) return;
  diagnosticExportBusy = true; setActionBusy($('pp-export-diagnostics'), true);
  try {
    const source = await readProvenance(), measured = updateDiagnostics(performance.now(), true);
    const capturedAt = new Date().toISOString();
    const report = {
      schema: 'pocket-diagnostics-v1', capturedAt, source,
      browser: {userAgent: navigator.userAgent, viewport: {width: innerWidth, height: innerHeight, pixelRatio: devicePixelRatio}, secureContext: isSecureContext},
      controller: {mode, connectionState, connectionReason, status: statusMessage, suspended, stale, validImuSamples: count, motion: {...lastMotion}, neutral: {...(replay ? replay.current()?.neutral ?? replay.recording.neutral : mapper.neutral)}},
      setup: {preset: validatePreset(preset), matrix: {...companion.layout}},
      measurements: measured,
      hardwareAcceptance: 'Not established by this host snapshot',
    };
    download('pocket-diagnostics-' + capturedAt.replace(/[:.]/g, '-') + '.json', new Blob([JSON.stringify(report, null, 2)], {type: 'application/json'}));
    status('Report export requested with this browser’s measurements and setup. Confirm the completed file before reloading.');
  } catch (error) { status('Diagnostics: ' + error.message); }
  finally { diagnosticExportBusy = false; setActionBusy($('pp-export-diagnostics'), false); }
});

function refreshUi(now) {
  const motion = `X ${lastMotion.x.toFixed(2)} · Y ${lastMotion.y.toFixed(2)} · Twist ${lastMotion.twist.toFixed(2)}`;
  $('pp-info').textContent = hardwareMode() ? `${count} IMU samples · R ${Math.round(raw.roll)}° · P ${Math.round(raw.pitch)}° · Z ${Math.round(raw.yawRate)}°/s` : motion;
  if (mode === 'sim' && $('pp-demo').value !== 'manual') {
    roll.value = raw.roll; pitch.value = raw.pitch; twist.value = raw.yawRate; updateSliderLabels();
  }
  const metrics = plasma()?.diagnostics?.();
  syncRendererStatus(metrics);
  const ready = rendererState.state === 'ready';
  $('pp-runtime-info').textContent = metrics?.presentedFrames ? `${metrics.presentedFrames.toLocaleString()} terminal frames` : ready ? 'Real PlasmaTerm terminal output' : 'Preview available while loading';
  if (recordingOpen) {
    const elapsed = Math.min(600000, now - recording.started);
    $('pp-record-summary').textContent = '● ' + formatDuration(elapsed);
    $('pp-take-info').textContent = `${formatDuration(elapsed)} · ${recording.frames.length.toLocaleString()} samples · recording`;
  }
  syncStageButton(); if (replay) syncReplayControls();
  syncMatrixTestControls(now);
  updateDiagnostics(now);
}
function frame() {
  // DOM controls use performance.now(). A RAF timestamp can be slightly earlier
  // than a control event in the same rendering turn, so use one monotonic clock.
  const now = performance.now();
  const dt = lastTick ? Math.min(250, now - lastTick) : 0; lastTick = now;
  const ready = Boolean(plasma()?.ready);
  if (ready && !runtimeWasReady) {
    fitWorkspace();
    if (stageOnLoad) {
      stageOnLoad = false;
      if (document.querySelector('#visual-mode')?.getAttribute('aria-pressed') !== 'true') document.querySelector('#visual-mode')?.click();
      syncStageButton();
    }
    if (!statusMessage) status('Studio ready. Move the sliders or choose a motion path.');
  }
  runtimeWasReady = ready;
  const key = [preset.composition, preset.intensity, preset.scale].join('/');
  if (key !== applied && plasma()?.composition(preset.composition, preset.intensity, preset.scale)) applied = key;
  if (!suspended) {
    if (mode === 'sim') {
      if ($('pp-demo').value !== 'manual') demoTime += dt / 1000 * Number($('pp-demo-speed').value);
      if (now - lastSim >= 33) {
        lastSim = now;
        const sample = $('pp-demo').value === 'manual'
          ? {...zeroSample(), roll: Number(roll.value), pitch: Number(pitch.value), yawRate: Number(twist.value)}
          : demoMotion($('pp-demo').value, demoTime);
        onSample(sample, now);
      }
    }
    if (mode === 'replay' && replay) {
      advanceReplay(now);
      if (now - lastReplayMove >= 33) { lastReplayMove = now; move(replay.motion()); }
    }
    if (hardwareMode() && (!hasSample || now - lastSample > 750) && !stale) {
      stale = true; move(mapper.idle()); device?.clearPending?.();
      stopMatrixTest();
      finishRecording('Take saved because device motion stopped.');
      updateMode(); status('Device motion is stale. Controls are neutral and LED output is inhibited.');
    }
    if (recordingOpen && !recording.active) finishRecording('Recording limit reached. The take is ready to play or export.');
    if (now - lastLed >= 100) {
      lastLed = now;
      const testWasActive = companion.active, test = companion.sample(now);
      if (testWasActive && !test) { lastRgb = null; syncMatrixTestControls(now); status('Five-second light test finished. Normal companion mode restored.'); }
      const result = test ? {rgb: test.rgb, source: 'test-' + test.pattern} : matrixFrame(preset.led, lastMotion, now / 700, plasma()?.sampleLed?.(), stale);
      ledSource = result.source;
      // A diagnostic pixel/row must never inherit ghost pixels from smoothing.
      lastRgb = test ? result.rgb : smoothRgb(lastRgb, result.rgb);
      const wire = mapMatrixFrame(lastRgb, companion.layout);
      paintPreview($('pp-led'), lastRgb); paintPreview($('pp-wire'), wire);
      $('pp-led-source').textContent = result.source + (stale ? ' · device output inhibited' : '');
      if (device && hasSample && !stale) device.sendLed(dimRgb(wire), seq++ & 65535);
    }
  }
  if (now - lastUi >= 150) { lastUi = now; refreshUi(now); }
  requestAnimationFrame(frame);
}
syncControls(); syncLibrary(); syncMatrixLayout(); syncTestIndex(); updateMode();
window.__pocketDiagnostics = () => ({
  mode, stale, count, ledSource, composition: preset.composition, plasmaReady: Boolean(plasma()?.ready),
  rendererState: {...rendererState},
  motion: {...lastMotion}, suspended, connectionState, presetCount: library.entries.length,
  recording: {active: recordingOpen, samples: recording.frames.length, duration: recording.frames.at(-1)?.ms ?? 0},
  replay: replay ? {playing: replay.playing, position: replay.position, duration: replay.duration, loop: replay.loop, rate: replay.rate, skipped: replaySkipped} : null,
  companion: {layout: {...companion.layout}, testing: companion.active, pattern: companion.test?.pattern ?? null, index: companion.test?.index ?? null},
  transport: device?.stats ?? null,
  performance: diagnosticData,
});
requestAnimationFrame(frame);
