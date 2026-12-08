/* Execute the actual controller callbacks with deterministic file I/O and a
 * minimal DOM boundary. This checks source ownership, not browser timing.
 */
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';
import {MotionMapper, DEFAULT_MAPPING} from '../web/pocket/motion.mjs';
import {MotionRecording, ReplayTimeline, parseRecording, formatDuration, MAX_RECORDING_BYTES} from '../web/pocket/recording.mjs';
import {DEFAULT_PRESET, MAX_PRESET_BYTES, PresetLibrary, loadPreset, savePreset, parsePreset, presetFile, validatePreset} from '../web/pocket/studio.mjs';

const sample = (roll = 0, touch = 0) => ({roll, pitch: 0, yawRate: 0, boot: false, shake: false, touch});
const take = (frames = [{ms: 0, sample: sample()}, {ms: 500, sample: sample(20, 2)}, {ms: 20000, sample: sample()}]) => ({
  schema: 'pocket-motion-v1', neutral: {roll: 0, pitch: 0}, mapping: {...DEFAULT_MAPPING}, frames,
});

function controllerHost() {
  const source = readFileSync(new URL('../web/pocket/controller.mjs', import.meta.url), 'utf8');
  function block(start, end) {
    const from = source.indexOf(start), to = source.indexOf(end, from);
    assert.ok(from >= 0 && to > from, `controller block: ${start}`);
    return source.slice(from, to);
  }
  const nodes = new Map(), gestures = [], downloads = [], stored = new Map();
  const storage = {getItem: key => stored.get(key) ?? null, setItem: (key, value) => stored.set(key, value)};
  let now = 100;
  function element(id) {
    if (!nodes.has(id)) nodes.set(id, {
      value: id === 'pp-rate' ? '1' : '', checked: false, files: [], handlers: new Map(), attributes: new Map(),
      addEventListener(name, callback) { this.handlers.set(name, callback); },
      setAttribute(name, value) { this.attributes.set(name, value); },
      click() { return this.handlers.get('click')?.(); },
    });
    return nodes.get(id);
  }
  const context = vm.createContext({
    $: element, MotionMapper, ReplayTimeline, parseRecording, formatDuration, MAX_RECORDING_BYTES, Blob,
    preset: structuredClone(DEFAULT_PRESET), mapper: new MotionMapper(), recording: new MotionRecording(),
    MAX_PRESET_BYTES, parsePreset, validatePreset, applied: '', savePreset, storage,
    library: new PresetLibrary(storage), storageAvailable: true, companion: {persisted: true},
    importGeneration: 0, generation: 0, mode: 'sim', replay: null, captured: null, replaySkipped: 0,
    recordingOpen: false, suspended: false, document: {hidden: false}, performance: {now: () => now},
    device: null, connectionState: 'idle', connectionReason: '', previousConnection: null,
    measurement: {reset() {}}, hasSample: false, stale: false, lastSample: 0, count: 0,
    lastRgb: null, raw: sample(), lastMotion: {x: 0, y: 0, twist: 0, magnitude: 0},
    lastTick: 0, lastSim: 0, lastLed: 0, statusMessage: '',
    hardwareMode: () => context.mode === 'usb' || context.mode === 'bridge',
    idleMotion: () => ({x: 0, y: 0, twist: 0, magnitude: 0}), plasma: () => ({motion() {}}),
    updateMode() { if (context.replay) context.syncReplayControls(); }, syncControls() {}, stopMatrixTest() {},
    applyGestures: result => gestures.push(result), download: (name, blob) => downloads.push({name, blob}),
  });
  vm.runInContext("'use strict';\n" + [
    block('function zeroSample()', 'function setActionBusy('),
    block('function persist()', 'function move('),
    block('function move(', 'function command('),
    block('function finishRecording(', 'function setComposition('),
    block('function showNeutral(', 'function onFrame('),
    block('function release()', 'function simulate()'),
    block('function applyPreset(', "$('pp-saved').addEventListener"),
    block("$('pp-load-preset').addEventListener", "$('pp-delete-preset').addEventListener"),
    block("$('pp-preset-file').addEventListener", 'for (const pattern of COMMISSIONING_PATTERNS)'),
    block("$('pp-record').addEventListener", 'function suspendMotion('),
    block('function suspendMotion(', "window.addEventListener('blur'"),
  ].join('\n'), context);
  return {
    context, gestures, downloads, storage, element, at: value => { now = value; }, click: id => element(id).click(),
    sample: value => context.onSample(value, now),
    import(data, id = 'pp-file') {
      const text = JSON.stringify(data);
      let resolve, reject;
      element(id).files = [{size: Buffer.byteLength(text), text: () => new Promise((yes, no) => { resolve = yes; reject = no; })}];
      const completion = element(id).handlers.get('change')();
      return {completion, resolve: () => resolve(text), reject: () => reject(new Error('fixture delayed file failure'))};
    },
  };
}

test('an import completed on an inactive page stays paused until explicit Play after return', async () => {
  for (const hidden of [false, true]) {
    const host = controllerHost(), pending = host.import(take());
    host.at(120); host.context.document.hidden = hidden; host.context.suspendMotion('Page inactive.');
    host.at(200); pending.resolve(); await pending.completion;
    assert.equal(host.context.suspended, true);
    assert.equal(host.context.replay.playing, false);
    assert.equal(host.context.replay.position, 0);
    assert.match(host.context.statusMessage, /paused/);
    host.at(10200); host.context.document.hidden = false; host.context.resumeMotion(); host.context.advanceReplay(10200);
    assert.equal(host.context.replay.position, 0);
    assert.equal(host.gestures.length, 0);
    assert.deepEqual({...host.context.lastMotion}, {x: 0, y: 0, twist: 0, magnitude: 0});
    host.click('pp-play'); host.context.advanceReplay(10700);
    assert.equal(host.context.replay.position, 500);
    assert.equal(host.gestures.length, 1);
    assert.equal(host.gestures[0].next, true);
  }
});

test('a new recording keeps ownership and remains exportable after an older maximum-sized import finishes', async () => {
  const host = controllerHost();
  const pending = host.import(take(Array.from({length: 18000}, (_, index) => ({ms: index * 33, sample: sample()}))));
  host.at(120); host.click('pp-record');
  host.at(150); host.sample(sample(42)); host.at(180); host.sample(sample(43));
  const status = host.context.statusMessage;
  host.at(200); pending.resolve(); await pending.completion;
  assert.equal(host.context.mode, 'sim');
  assert.equal(host.context.replay, null);
  assert.equal(host.context.recordingOpen, true);
  assert.equal(host.context.statusMessage, status);
  host.at(210); host.sample(sample(44)); host.click('pp-record'); host.click('pp-export');
  const exported = parseRecording(await host.downloads.at(-1).blob.text());
  assert.deepEqual(exported.frames.map(frame => frame.sample.roll), [42, 43, 44]);
});

test('a superseded file-read failure cannot replace the newer recording status', async () => {
  const host = controllerHost(), pending = host.import(take());
  host.at(120); host.click('pp-record'); host.at(150); host.sample(sample(42));
  const status = host.context.statusMessage;
  pending.reject(); await pending.completion;
  assert.equal(host.context.statusMessage, status);
  assert.equal(host.context.recordingOpen, true);
  assert.equal(host.context.recording.frames.length, 1);
});

test('only the newest file import can publish its take or completion status', async () => {
  const host = controllerHost(), older = host.import(take());
  const newer = host.import(take([{ms: 0, sample: sample(30)}, {ms: 2000, sample: sample()}]));
  newer.resolve(); await newer.completion;
  const status = host.context.statusMessage;
  older.resolve(); await older.completion;
  assert.equal(host.context.replay.duration, 2000);
  assert.equal(host.context.captured.frames[0].sample.roll, 30);
  assert.equal(host.context.statusMessage, status);
});

test('an explicit source change still cancels a pending import', async () => {
  const host = controllerHost(), pending = host.import(take());
  host.context.release();
  pending.resolve(); await pending.completion;
  assert.equal(host.context.mode, 'sim');
  assert.equal(host.context.replay, null);
  assert.match(host.context.statusMessage, /import cancelled because the motion source changed/);
});

test('older preset completion and read errors preserve the newer recording and its status', async () => {
  for (const outcome of ['resolve', 'reject']) {
    const host = controllerHost();
    const pending = host.import(presetFile('Older preset', {...DEFAULT_PRESET, composition: 8}), 'pp-preset-file');
    host.at(120); host.click('pp-record'); host.at(150); host.sample(sample(33));
    const status = host.context.statusMessage;
    pending[outcome](); await pending.completion;
    assert.equal(host.context.statusMessage, status, outcome);
    assert.equal(host.context.recordingOpen, true);
    assert.equal(host.context.preset.composition, 0);
    host.click('pp-record'); host.click('pp-export');
    const exported = parseRecording(await host.downloads.at(-1).blob.text());
    assert.deepEqual(exported.frames.map(frame => frame.sample.roll), [33]);
  }
});

test('named Load keeps its setup, saved state, take and status after older file reads settle', async t => {
  for (const kind of ['preset', 'motion']) for (const outcome of ['resolve', 'reject']) {
    await t.test(`${kind} ${outcome}`, async () => {
      const host = controllerHost();
      const retained = parseRecording(JSON.stringify(take([{ms: 0, sample: sample(12)}, {ms: 500, sample: sample(13)}])));
      host.context.captured = retained;
      const named = host.context.library.save('Named setup', {...DEFAULT_PRESET, composition: 5, scale: 1.4});
      host.element('pp-saved').value = named.id;
      const pending = kind === 'preset'
        ? host.import(presetFile('Older preset', {...DEFAULT_PRESET, composition: 8, scale: .6}), 'pp-preset-file')
        : host.import(take());
      host.click('pp-load-preset');
      const status = host.context.statusMessage;
      assert.deepEqual(host.context.preset, named.preset);
      assert.deepEqual(loadPreset(host.storage), named.preset);
      pending[outcome](); await pending.completion;
      assert.deepEqual(host.context.preset, named.preset);
      assert.deepEqual(loadPreset(host.storage), named.preset);
      assert.equal(host.context.mode, 'sim');
      assert.equal(host.context.replay, null);
      assert.equal(host.context.captured, retained);
      assert.equal(host.context.statusMessage, status);
      host.click('pp-export');
      assert.deepEqual(parseRecording(await host.downloads.at(-1).blob.text()), retained);
    });
  }
});

test('an owned preset read still loads or reports its source cancellation and read error', async () => {
  for (const outcome of ['load', 'source-change', 'read-error']) {
    const host = controllerHost();
    const pending = host.import(presetFile('Chosen preset', {...DEFAULT_PRESET, composition: 5}), 'pp-preset-file');
    if (outcome === 'source-change') host.context.release();
    if (outcome === 'read-error') pending.reject(); else pending.resolve();
    await pending.completion;
    assert.equal(host.context.preset.composition, outcome === 'load' ? 5 : 0);
    assert.equal(loadPreset(host.storage).composition, outcome === 'load' ? 5 : 0);
    assert.match(host.context.statusMessage, outcome === 'load' ? /Loaded “Chosen preset”/
      : outcome === 'source-change' ? /Preset import cancelled because the motion source changed/
      : /Preset: fixture delayed file failure/);
  }
});
