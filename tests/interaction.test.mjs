import assert from 'node:assert/strict';
import test from 'node:test';
import {MotionMapper, DEFAULT_MAPPING} from '../web/pocket/motion.mjs';
import {
  availableStorage, loadPreset, savePreset, DEFAULT_PRESET, PRESET_KEY, LIBRARY_KEY,
  PresetLibrary, MAX_PRESETS, parsePreset, presetFile, validateLibrary, demoMotion,
} from '../web/pocket/studio.mjs';
import {
  MotionRecording, ReplayTimeline, validateRecording, parseRecording, recordedSample,
  MAX_RECORDING_FRAMES, MAX_RECORDING_MS, formatDuration,
} from '../web/pocket/recording.mjs';

const sample = (extra = {}) => ({roll: 0, pitch: 0, yawRate: 0, boot: false, touch: 0, shake: false, ...extra});
const trace = (frames = [{ms: 0, sample: sample()}, {ms: 1000, sample: sample({roll: 35})}]) => ({
  schema: 'pocket-motion-v1', mapping: {...DEFAULT_MAPPING}, neutral: {roll: 0, pitch: 0}, frames,
});
const storage = () => {
  const values = new Map();
  return {getItem: key => values.get(key) ?? null, setItem: (key, value) => values.set(key, value)};
};

test('a denied storage getter and corrupt persisted data keep the simulator usable', () => {
  const denied = Object.defineProperty({}, 'localStorage', {get() { throw new DOMException('Denied', 'SecurityError'); }});
  assert.equal(availableStorage(denied), null);
  assert.deepEqual(loadPreset(availableStorage(denied)), DEFAULT_PRESET);
  assert.equal(savePreset(null, DEFAULT_PRESET), false);
  const disk = storage(); disk.setItem(PRESET_KEY, '{partial');
  assert.deepEqual(loadPreset(disk), DEFAULT_PRESET);
  disk.setItem(PRESET_KEY, JSON.stringify({...DEFAULT_PRESET, composition: 500}));
  assert.deepEqual(loadPreset(disk), DEFAULT_PRESET);
});

test('current preset round-trips without changing saved donor configuration', () => {
  const disk = storage(); disk.setItem('plasma-config', 'retained upstream configuration');
  const next = {...DEFAULT_PRESET, composition: 3, intensity: .35, mapping: {...DEFAULT_MAPPING, roll: -1}};
  assert.equal(savePreset(disk, next), true);
  assert.deepEqual(loadPreset(disk), next);
  assert.equal(disk.getItem('plasma-config'), 'retained upstream configuration');
});

test('named presets preserve independent snapshots and support explicit replace plus undo', () => {
  const disk = storage(), library = new PresetLibrary(disk);
  const source = {...DEFAULT_PRESET, mapping: {...DEFAULT_MAPPING}};
  const first = library.save('  Quiet   waves  ', source, {now: 123});
  source.mapping.roll = -2;
  const second = library.save('Second', source, {now: 123});
  assert.notEqual(first.id, second.id);
  assert.equal(first.name, 'Quiet waves');
  assert.equal(first.preset.mapping.roll, 1);
  library.save('Quiet waves revised', {...DEFAULT_PRESET, composition: 6}, {id: first.id, now: 124});
  assert.equal(library.entries.length, 2);
  const deleted = library.remove(first.id);
  assert.equal(library.entries.length, 1);
  library.restore(deleted);
  assert.deepEqual(new PresetLibrary(disk).entries, library.entries);
  assert.throws(() => library.restore(deleted));
  assert.throws(() => library.save('Missing', DEFAULT_PRESET, {id: 'missing'}));
});

test('preset limits and storage quotas never discard the in-memory preset', () => {
  const disk = {getItem: () => null, setItem() { throw new Error('QuotaExceeded'); }};
  const library = new PresetLibrary(disk);
  for (let i = 0; i < MAX_PRESETS; i++) library.save(`Preset ${i}`, DEFAULT_PRESET, {now: i});
  assert.equal(library.persisted, false);
  assert.equal(library.entries.length, MAX_PRESETS);
  assert.throws(() => library.save('Overflow', DEFAULT_PRESET));
  library.save('Replacement', DEFAULT_PRESET, {id: library.entries[0].id});
  assert.equal(library.entries.length, MAX_PRESETS);
});

test('delete, fill and undo retain an exportable snapshot without replacing a saved preset', () => {
  const disk = storage(), library = new PresetLibrary(disk);
  for (let index = 0; index < MAX_PRESETS; index++) library.save(`Preset ${index}`, DEFAULT_PRESET, {now: index});
  const deleted = library.remove(library.entries[0].id), original = structuredClone(deleted);
  library.save('New after deletion', {...DEFAULT_PRESET, composition: 7}, {now: MAX_PRESETS});
  const before = structuredClone(library.entries), persisted = disk.getItem(LIBRARY_KEY);
  assert.throws(() => library.restore(deleted), /full \(24 presets\).*Export the deleted preset/);
  assert.deepEqual(library.entries, before);
  assert.equal(disk.getItem(LIBRARY_KEY), persisted);
  assert.deepEqual(deleted, original);
  const exported = parsePreset(JSON.stringify(presetFile(deleted.name, deleted.preset)));
  assert.equal(exported.name, 'Preset 0');
  assert.deepEqual(exported.preset, original.preset);
  assert.equal(library.entries.length, MAX_PRESETS);
  assert.equal(library.entries.at(-1).preset.composition, 7);
  assert.deepEqual(new PresetLibrary(disk).entries, before);
});

test('preset import is versioned, canonical and rejects malformed or oversized data', () => {
  const file = presetFile('Vortex', {...DEFAULT_PRESET, composition: 3});
  assert.deepEqual(parsePreset(JSON.stringify({...file, arbitrary: 'ignored'})), file);
  assert.throws(() => parsePreset(JSON.stringify({...file, schema: 'pocket-motion-v1'})));
  assert.throws(() => parsePreset(JSON.stringify({...file, name: ''})));
  assert.throws(() => parsePreset(JSON.stringify({...file, preset: {...file.preset, scale: 0}})));
  assert.throws(() => parsePreset(' '.repeat(128 * 1024 + 1)));
  assert.throws(() => validateLibrary({schema: LIBRARY_KEY, entries: [{id: '__proto__'}]}));
});

test('hardware-free demo paths are deterministic, smooth and bounded', () => {
  for (const pattern of ['manual', 'orbit', 'figure8', 'sway']) {
    let previous = demoMotion(pattern, 0, 2);
    for (let i = 1; i <= 3000; i++) {
      const next = demoMotion(pattern, i / 30, 2);
      assert.deepEqual(next, demoMotion(pattern, i / 30, 2));
      assert.ok(Math.abs(next.roll) <= 35 && Math.abs(next.pitch) <= 28 && Math.abs(next.yawRate) <= 140);
      assert.ok(Math.abs(next.roll - previous.roll) < 1.5 && Math.abs(next.pitch - previous.pitch) < 2);
      assert.equal(next.boot || next.shake || next.touch, 0);
      previous = next;
    }
  }
  assert.throws(() => demoMotion('unknown', 0));
});

test('recordings canonicalize protocol samples and retain independent export copies', () => {
  const recording = new MotionRecording();
  const neutral = {roll: 9, pitch: -3}, mapping = {...DEFAULT_MAPPING};
  recording.start(500, neutral, mapping);
  neutral.roll = 30; mapping.roll = -1;
  const raw = sample({roll: 9, seq: 123, type: 'imu', ms: 999});
  recording.capture(raw, 500); raw.roll = 50;
  recording.capture(sample({roll: 15}), 600);
  const exported = recording.stop();
  assert.equal(exported.frames[0].sample.roll, 9);
  assert.equal(exported.frames[0].sample.seq, undefined);
  assert.equal(exported.neutral.roll, 9);
  assert.equal(exported.mapping.roll, 1);
  exported.frames[0].sample.roll = 90;
  assert.equal(recording.stop().frames[0].sample.roll, 9);
  assert.deepEqual(parseRecording(JSON.stringify(recording.stop())), recording.stop());
});

test('recording budgets stop exactly at capacity and reject clock reversal', () => {
  const recording = new MotionRecording(); recording.start(0, {roll: 0, pitch: 0}, DEFAULT_MAPPING);
  for (let i = 0; i < MAX_RECORDING_FRAMES + 1; i++) recording.capture(sample(), i * 30);
  assert.equal(recording.frames.length, MAX_RECORDING_FRAMES);
  assert.equal(recording.stopReason, 'samples');
  assert.equal(recording.active, false);
  recording.start(500, {roll: 0, pitch: 0}, DEFAULT_MAPPING);
  assert.throws(() => recording.capture(sample(), 499));
  recording.capture(sample(), 500);
  recording.capture(sample(), 500 + MAX_RECORDING_MS + 1);
  assert.equal(recording.frames.length, 1);
  assert.equal(recording.stopReason, 'duration');
});

test('invalid replay input cannot become active motion or truthy synthetic button presses', () => {
  for (const change of [
    {roll: undefined}, {pitch: NaN}, {yawRate: Infinity}, {roll: 181}, {yawRate: 4001},
    {boot: 'false'}, {shake: 1}, {touch: -1}, {touch: 4}, {touch: 1.2},
  ]) assert.throws(() => recordedSample(sample(change)));
  for (const frames of [
    [], [{ms: -1, sample: sample()}], [{ms: NaN, sample: sample()}],
    [{ms: 50, sample: sample()}, {ms: 49, sample: sample()}],
    [{ms: MAX_RECORDING_MS + 1, sample: sample()}],
  ]) assert.throws(() => validateRecording(trace(frames)));
  assert.throws(() => validateRecording({...trace(), neutral: {roll: 181, pitch: 0}}));
  assert.throws(() => parseRecording('{"schema":"pocket-motion-v1","frames":[null]}'));
});

test('replay reproduces calibrated outputs and gesture edges at recorded timestamps', () => {
  const data = trace(Array.from({length: 100}, (_, i) => ({ms: i * 33, sample: sample({
    roll: 35 * Math.sin(i / 12), pitch: 15 * Math.cos(i / 10), yawRate: i % 4 ? 80 : 0,
    boot: i === 30, shake: i === 60 || i === 61, touch: i === 70 ? 1 : 0,
  })})));
  const live = new MotionMapper(data.mapping); live.center(data.neutral);
  const expected = data.frames.map(frame => live.update(frame.sample, frame.ms));
  const replay = new ReplayTimeline(data); replay.play(10000);
  const actual = [];
  for (let i = 0; i < data.frames.length; i++) {
    const packet = replay.update(10000 + i * 33);
    actual.push(...packet.frames.map(frame => frame.result));
  }
  assert.deepEqual(actual, expected);
  assert.equal(replay.ended, true);
  assert.deepEqual(replay.motion(), {x: 0, y: 0, twist: 0, magnitude: 0});
});

test('pause and resume exclude hidden time and never continue a recorded twist', () => {
  const replay = new ReplayTimeline(trace([
    {ms: 0, sample: sample({yawRate: 200})},
    {ms: 2000, sample: sample()},
  ]));
  replay.play(100); replay.update(400);
  assert.equal(replay.position, 300);
  assert.ok(replay.motion().twist > 0);
  replay.pause(400); replay.update(10000);
  assert.equal(replay.position, 300);
  assert.equal(replay.motion().twist, 0);
  replay.play(10000); replay.update(10100);
  assert.equal(replay.position, 400);
});

test('seeking and scrubbing select recorded motion without re-firing historical actions', () => {
  const replay = new ReplayTimeline(trace([
    {ms: 0, sample: sample()},
    {ms: 100, sample: sample({roll: 30, touch: 1})},
    {ms: 200, sample: sample({roll: -30})},
    {ms: 300, sample: sample({touch: 2})},
    {ms: 400, sample: sample()},
  ]));
  replay.play(0); replay.update(0);
  assert.equal(replay.seek(150, 10).sample.roll, 30);
  const packet = replay.update(110);
  assert.equal(packet.frames.length, 1);
  assert.equal(packet.frames[0].ms, 200);
  assert.equal(packet.frames[0].result.previous, false);
  const next = replay.update(160);
  assert.equal(next.frames[0].result.next, true);
  replay.seek(400, 170);
  assert.equal(replay.playing, false);
  replay.play(180);
  assert.equal(replay.position, 0);
  assert.equal(replay.update(180).frames[0].ms, 0);
});

test('playback speed and loops are bounded, including long stalls and zero-duration files', () => {
  const replay = new ReplayTimeline(trace(Array.from({length: 1000}, (_, i) => ({ms: i, sample: sample()}))), {loop: true});
  replay.play(0); replay.setRate(2);
  replay.update(100);
  assert.equal(replay.position, 200);
  const stalled = replay.update(100000);
  assert.ok(stalled.frames.length <= 120);
  assert.ok(stalled.skipped > 1000);
  assert.equal(stalled.looped, true);
  assert.equal(replay.playing, true);
  assert.throws(() => replay.setRate(100));
  assert.throws(() => replay.update(99999));
  const instant = new ReplayTimeline(trace([{ms: 0, sample: sample()}]), {loop: true});
  instant.play(0);
  assert.equal(instant.update(0).frames.length, 1);
  assert.equal(instant.playing, false);
  assert.equal(instant.update(1000).frames.length, 0);
});

test('time labels remain legible at the full ten-minute recording bound', () => {
  assert.equal(formatDuration(0), '0:00.0');
  assert.equal(formatDuration(119999), '1:59.9');
  assert.equal(formatDuration(600000), '10:00.0');
});
