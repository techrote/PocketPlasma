import test from 'node:test';
import assert from 'node:assert/strict';
import {MotionMapper, validateMapperState, replayMotion} from '../web/pocket/motion.mjs';
import {MotionRecording, ReplayTimeline, validateRecording} from '../web/pocket/recording.mjs';

const sample = (extra = {}) => ({roll: 0, pitch: 0, yawRate: 0, boot: false, touch: 0, shake: false, ...extra});
const closeResult = (actual, expected) => {
  for (const key of ['x', 'y', 'twist', 'magnitude']) assert.ok(Math.abs(actual.motion[key] - expected.motion[key]) < 1e-12, key);
  for (const key of ['previous', 'next', 'shake', 'recenter']) assert.equal(actual[key], expected[key], key);
};

test('a take started during settled motion reproduces the existing filter instead of ramping from zero', () => {
  const live = new MotionMapper();
  for (let now = 0; now <= 1000; now += 40) live.update(sample({roll: 35, yawRate: 100}), now);
  const recording = new MotionRecording(), start = 1020;
  recording.start(start, live.neutral, live.mapping, live.snapshot(start));
  const expected = [];
  for (let index = 0; index < 100; index++) {
    const now = 1040 + index * 33, raw = sample({roll: 35 * Math.cos(index / 12), pitch: 20 * Math.sin(index / 10), yawRate: 100 * Math.cos(index / 20)});
    recording.capture(raw, now); expected.push(live.update(raw, now));
  }
  const saved = validateRecording(JSON.parse(JSON.stringify(recording.stop())));
  const replay = new ReplayTimeline(saved);
  assert.ok(replay.frames[0].result.motion.x > .99);
  replay.frames.forEach((frame, index) => closeResult(frame.result, expected[index]));
  assert.deepEqual(replayMotion(saved.frames, saved.mapping, saved.neutral, saved.initialState), replay.frames.map(frame => frame.result));
});

test('held BOOT, touch and shake do not re-fire when recording starts, and shake cooldown survives', () => {
  const live = new MotionMapper(), held = sample({roll: 9, boot: true, touch: 1, shake: true});
  live.update(held, 1000);
  const recording = new MotionRecording(), start = 1020;
  recording.start(start, live.neutral, live.mapping, live.snapshot(start));
  const frames = [
    [20, held], [50, sample()], [700, sample({touch: 1, shake: true})],
    [800, sample()], [1780, sample({shake: true})], [1800, sample({shake: true})],
  ];
  const expected = frames.map(([offset, raw]) => {
    recording.capture(raw, start + offset); return live.update(raw, start + offset);
  });
  const replay = new ReplayTimeline(recording.stop());
  replay.frames.forEach((frame, index) => closeResult(frame.result, expected[index]));
  assert.deepEqual(replay.frames[0].result, {motion: {x: 0, y: 0, twist: 0, magnitude: 0}, previous: false, next: false, shake: false, recenter: false});
  assert.equal(replay.frames[2].result.shake, false);
  assert.equal(replay.frames[4].result.shake, true);
  assert.equal(replay.frames[5].result.shake, false);
});

test('the initial response is retained before a sparse first sample and long gaps use the existing filter cap', () => {
  const live = new MotionMapper(); live.update(sample({roll: 25, yawRate: 80}), 0);
  const start = 10000, initial = live.snapshot(start), recording = new MotionRecording();
  assert.equal(initial.sampleAgeMs, 250);
  assert.equal(initial.shakeCooldownMs, 0);
  recording.start(start, live.neutral, live.mapping, initial);
  const first = sample({roll: -35, yawRate: 0}); recording.capture(first, start + 500);
  const expected = live.update(first, start + 500);
  recording.capture(sample(), start + 1000);
  const replay = new ReplayTimeline(recording.stop()); replay.play(20000); replay.update(20300);
  assert.deepEqual(replay.motion(), initial.filtered);
  closeResult(replay.frames[0].result, expected);
  replay.pause(20300);
  assert.deepEqual(replay.motion(), {x: 0, y: 0, twist: 0, magnitude: 0});
});

test('legacy motion files remain valid and new initial state is an independent bounded snapshot', () => {
  const mapper = new MotionMapper(), recording = new MotionRecording();
  recording.start(0, mapper.neutral, mapper.mapping); recording.capture(sample({roll: 30}), 40);
  const legacy = recording.stop();
  assert.equal(Object.hasOwn(legacy, 'initialState'), false);
  assert.doesNotThrow(() => new ReplayTimeline(legacy));
  mapper.update(sample({roll: 35}), 100);
  const state = mapper.snapshot(120), original = structuredClone(state);
  recording.start(120, mapper.neutral, mapper.mapping, state);
  state.filtered.x = -1;
  recording.capture(sample({roll: 35}), 140);
  const saved = recording.stop();
  assert.deepEqual(saved.initialState, original);
  saved.initialState.filtered.x = -1;
  assert.deepEqual(recording.stop().initialState, original);
  assert.ok(mapper.filtered.x > 0);
});

test('invalid snapshot state cannot mutate a live mapper, accepted take or imported replay', () => {
  const mapper = new MotionMapper(); mapper.update(sample({roll: 30}), 100);
  const valid = mapper.snapshot(120), before = {...mapper.filtered};
  const bad = [
    {...valid, bootHeld: 'false'}, {...valid, touch: 4}, {...valid, sampleAgeMs: 251},
    {...valid, shakeCooldownMs: 1801}, {...valid, filtered: {...valid.filtered, x: Infinity}},
    {...valid, filtered: {...valid.filtered, magnitude: -1}}, {...valid, schema: 'wrong'},
  ];
  const recording = new MotionRecording(); recording.start(120, mapper.neutral, mapper.mapping, valid); recording.capture(sample(), 140);
  const saved = recording.stop();
  for (const state of bad) {
    assert.throws(() => validateMapperState(state));
    assert.throws(() => mapper.restoreState(state));
    assert.deepEqual(mapper.filtered, before);
    assert.throws(() => validateRecording({...saved, initialState: state}));
    assert.throws(() => recording.start(200, {roll: 1, pitch: 1}, {roll: -1}, state));
    assert.deepEqual(recording.stop(), saved);
  }
  assert.throws(() => mapper.snapshot(99));
  assert.throws(() => mapper.restoreState(valid, -1));
});
