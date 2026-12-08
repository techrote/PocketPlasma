import {MotionMapper, validateMapping, validateMapperState} from './motion.mjs';

export const MAX_RECORDING_FRAMES = 18000;
export const MAX_RECORDING_MS = 600000;
export const MAX_RECORDING_BYTES = 6 * 1024 * 1024;
const MAX_FRAME_BATCH = 120;
const idleMotion = () => ({x: 0, y: 0, twist: 0, magnitude: 0});

function neutralPose(value) {
  if (!value || !['roll', 'pitch'].every(key => Number.isFinite(value[key]) && Math.abs(value[key]) <= 180)) {
    throw new RangeError('Recording neutral orientation is invalid');
  }
  return {roll: value.roll, pitch: value.pitch};
}

export function recordedSample(value) {
  if (!value || typeof value !== 'object' || Array.isArray(value)
      || !['roll', 'pitch'].every(key => Number.isFinite(value[key]) && Math.abs(value[key]) <= 180)
      || !Number.isFinite(value.yawRate) || Math.abs(value.yawRate) > 4000
      || typeof value.boot !== 'boolean' || typeof value.shake !== 'boolean'
      || !Number.isInteger(value.touch) || value.touch < 0 || value.touch > 3) {
    throw new RangeError('Recording contains an invalid motion sample');
  }
  return {roll: value.roll, pitch: value.pitch, yawRate: value.yawRate, boot: value.boot, touch: value.touch, shake: value.shake};
}

export function validateRecording(value) {
  if (!value || value.schema !== 'pocket-motion-v1' || !Array.isArray(value.frames)
      || !value.frames.length || value.frames.length > MAX_RECORDING_FRAMES) {
    throw new RangeError('Choose a non-empty PocketPlasma motion recording');
  }
  const mapping = validateMapping(value.mapping), neutral = neutralPose(value.neutral);
  let previous = 0;
  const frames = value.frames.map(frame => {
    if (!frame || !Number.isFinite(frame.ms) || frame.ms < previous || frame.ms > MAX_RECORDING_MS) {
      throw new RangeError('Recording times must increase within ten minutes');
    }
    previous = frame.ms;
    return {ms: frame.ms, sample: recordedSample(frame.sample)};
  });
  const initialState = Object.hasOwn(value, 'initialState') ? validateMapperState(value.initialState) : undefined;
  return {schema: 'pocket-motion-v1', neutral, mapping, frames, ...(initialState ? {initialState} : {})};
}

export function parseRecording(text) {
  if (typeof text !== 'string' || text.length > MAX_RECORDING_BYTES) throw new RangeError('Motion file is too large');
  let value;
  try { value = JSON.parse(text); } catch { throw new RangeError('This is not a valid JSON recording'); }
  return validateRecording(value);
}

export class MotionRecording {
  constructor() { this.frames = []; this.started = null; this.active = false; this.stopReason = null; }

  start(now, neutral, mapping, initialState) {
    if (!Number.isFinite(now) || now < 0) throw new RangeError('Invalid recording start time');
    const nextNeutral = neutralPose(neutral), nextMapping = validateMapping(mapping);
    const nextState = initialState === undefined ? undefined : validateMapperState(initialState);
    this.neutral = nextNeutral; this.mapping = nextMapping; this.initialState = nextState;
    this.frames = []; this.started = now; this.last = now;
    this.active = true; this.stopReason = null;
  }

  capture(sample, now) {
    if (!this.active) return false;
    if (!Number.isFinite(now) || now < this.last) throw new RangeError('Recording time must increase');
    const elapsed = now - this.started;
    if (elapsed > MAX_RECORDING_MS) { this.active = false; this.stopReason = 'duration'; return false; }
    const clean = recordedSample(sample);
    this.frames.push({ms: elapsed, sample: clean}); this.last = now;
    if (this.frames.length >= MAX_RECORDING_FRAMES) { this.active = false; this.stopReason = 'samples'; }
    return true;
  }

  stop() {
    this.active = false; this.stopReason ??= 'manual';
    return {
      schema: 'pocket-motion-v1', neutral: {...this.neutral}, mapping: {...this.mapping},
      frames: this.frames.map(frame => ({ms: frame.ms, sample: {...frame.sample}})),
      ...(this.initialState ? {initialState: validateMapperState(this.initialState)} : {}),
    };
  }
}

// Locate the first frame strictly after a position. Seeking does not re-fire
// historical shake/touch actions, and never scans all samples on each RAF.
function after(frames, position) {
  let lo = 0, hi = frames.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (frames[mid].ms <= position) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

export class ReplayTimeline {
  constructor(value, {rate = 1, loop = false} = {}) {
    this.recording = validateRecording(value);
    const mapper = new MotionMapper(this.recording.mapping);
    mapper.center(this.recording.neutral);
    if (this.recording.initialState) mapper.restoreState(this.recording.initialState);
    this.frames = this.recording.frames.map(frame => ({
      ...frame, result: mapper.update(frame.sample, frame.ms), neutral: {...mapper.neutral},
    }));
    this.duration = this.frames.at(-1).ms;
    this.position = 0; this.index = 0; this.playing = false; this.ended = false;
    this.last = null; this.loop = Boolean(loop); this.setRate(rate);
  }

  setRate(rate) {
    if (![.25, .5, 1, 2].includes(rate)) throw new RangeError('Unsupported playback speed');
    this.rate = rate;
  }

  play(now) {
    this.checkTime(now);
    if (this.ended || this.position >= this.duration) { this.position = 0; this.index = 0; }
    this.last = now; this.playing = true; this.ended = false;
  }

  pause(now) { this.checkTime(now); this.last = now; this.playing = false; }

  stop(now) {
    this.checkTime(now);
    this.position = 0; this.index = 0; this.last = now; this.playing = false; this.ended = false;
  }

  seek(position, now) {
    this.checkTime(now);
    if (!Number.isFinite(position)) throw new RangeError('Invalid playback position');
    this.position = Math.max(0, Math.min(this.duration, position));
    this.index = after(this.frames, this.position);
    this.last = now; this.ended = this.position >= this.duration;
    if (this.ended) this.playing = false;
    return this.current();
  }

  current() {
    const index = after(this.frames, this.position) - 1;
    return index < 0 ? null : this.frames[index];
  }

  motion() { return this.playing ? {...(this.current()?.result.motion ?? this.recording.initialState?.filtered ?? idleMotion())} : idleMotion(); }

  update(now) {
    this.checkTime(now);
    if (this.last !== null && now < this.last) throw new RangeError('Playback time must increase');
    const dt = this.last === null ? 0 : now - this.last;
    this.last = now;
    if (!this.playing) return {frames: [], skipped: 0, looped: false, ended: this.ended};
    let next = this.position + dt * this.rate, batch, looped = false, skipped = 0;
    if (this.loop && this.duration > 0 && next >= this.duration) {
      const cycles = Math.floor(next / this.duration);
      next %= this.duration;
      const end = after(this.frames, next);
      // Complete one traversal and resume at the newest loop position. Additional
      // elapsed loops are skipped so a suspended tab cannot produce an event storm.
      batch = [...this.frames.slice(this.index), ...this.frames.slice(0, end)];
      skipped = Math.max(0, cycles - 1) * this.frames.length;
      this.index = end; looped = true;
    } else {
      next = Math.min(this.duration, next);
      const end = after(this.frames, next);
      batch = this.frames.slice(this.index, end); this.index = end;
      if (next >= this.duration) { this.playing = false; this.ended = true; }
    }
    this.position = next;
    if (batch.length > MAX_FRAME_BATCH) {
      skipped += batch.length - MAX_FRAME_BATCH;
      batch = batch.slice(-MAX_FRAME_BATCH);
    }
    return {frames: batch, skipped, looped, ended: this.ended};
  }

  checkTime(now) { if (!Number.isFinite(now) || now < 0) throw new RangeError('Invalid playback clock'); }
}

export function formatDuration(ms) {
  const tenths = Math.max(0, Math.floor((Number.isFinite(ms) ? ms : 0) / 100));
  return `${Math.floor(tenths / 600)}:${String(Math.floor(tenths / 10) % 60).padStart(2, '0')}.${tenths % 10}`;
}
