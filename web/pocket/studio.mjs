import {DEFAULT_MAPPING, validateMapping} from './motion.mjs';
export {MotionRecording, ReplayTimeline, validateRecording, parseRecording, formatDuration} from './recording.mjs';

const catalogue = [
  ['Original plasma', 'The original sine and radial field, with transient motion woven into the donor renderer.', '#6ce8c1'],
  ['Spectral tides', 'Crossing waves drift through one another. Roll and pitch steer their interference.', '#6bc8ff'],
  ['Cellular interference', 'Warped horizontal and vertical bands form a shifting cellular pattern.', '#e6bd70'],
  ['Vortex garden', 'Soft polar spirals bend around the centre. Try a slow orbit in the simulator.', '#bd9dff'],
  ['Kaleidoscope', 'Rotating radial symmetry turns small movements into repeating facets.', '#ff8fb1'],
  ['Julia orbit', 'A bounded quadratic escape field traces intricate, changing islands.', '#9bdc91'],
  ['Ripple basin', 'Two radial sources send overlapping rings across the field.', '#77d9e4'],
  ['Gravity lenses', 'Softened analytic lenses bend the field around moving centres.', '#f2b18b'],
  ['Woven turbulence', 'Nested sine warps weave flowing strands through the colour field.', '#c4d980'],
  ['Echo lattice', 'Interleaved waves build a slowly moving lattice with a softer motion response.', '#b9b4ff'],
  ['Solar filaments', 'Fine radial bands gather into bright, twisting filaments.', '#f8cb68'],
  ['Polar aurora', 'Warped vertical bands curl into curtains of colour.', '#89ebbc'],
];

export const COMPOSITIONS = Object.freeze(catalogue.map(([name, description, accent], id) => Object.freeze({
  id, name, description, accent,
  mapping: Object.freeze({...DEFAULT_MAPPING, smoothing: id === 3 ? 55 : id === 9 ? 180 : 90, curve: id === 5 ? 1.5 : 1}),
})));

export const PRESET_KEY = 'pocket-studio-v2';
export const LIBRARY_KEY = 'pocket-studio-library-v1';
export const MAX_PRESETS = 24;
export const MAX_PRESET_BYTES = 128 * 1024;
export const DEFAULT_PRESET = Object.freeze({
  composition: 0, intensity: 1, scale: 1, mapping: DEFAULT_MAPPING, led: 'live', shake: 'composition',
});

export function validatePreset(p) {
  if (!p || Array.isArray(p) || typeof p !== 'object'
      || !Number.isInteger(p.composition) || p.composition < 0 || p.composition >= COMPOSITIONS.length) {
    throw new RangeError('Choose a valid composition');
  }
  if (!Number.isFinite(p.intensity) || p.intensity < 0 || p.intensity > 2
      || !Number.isFinite(p.scale) || p.scale < .5 || p.scale > 2) {
    throw new RangeError('Field controls are outside their supported range');
  }
  if (!['live', 'motion', 'palette', 'status'].includes(p.led)
      || !['composition', 'palette', 'randomize', 'off'].includes(p.shake)) {
    throw new RangeError('Unknown matrix or shake mode');
  }
  return {
    composition: p.composition, intensity: p.intensity, scale: p.scale,
    mapping: validateMapping(p.mapping), led: p.led, shake: p.shake,
  };
}

// Getting window.localStorage can itself throw in a restricted/embedded browser.
// Call this before handing a storage object to the pure persistence helpers.
export function availableStorage(scope = globalThis) {
  try { return scope.localStorage ?? null; } catch { return null; }
}

export function loadPreset(storage) {
  try { return validatePreset(JSON.parse(storage?.getItem(PRESET_KEY))); }
  catch { return validatePreset(DEFAULT_PRESET); }
}

export function savePreset(storage, preset) {
  const value = JSON.stringify(validatePreset(preset));
  try {
    if (!storage) return false;
    storage.setItem(PRESET_KEY, value);
    return true;
  } catch { return false; }
}

function presetName(name) {
  if (typeof name !== 'string') throw new RangeError('Give the preset a name');
  const clean = name.trim().replace(/\s+/g, ' ');
  if (!clean || clean.length > 64 || /[\u0000-\u001f\u007f]/.test(clean)) {
    throw new RangeError('Preset names must contain 1–64 visible characters');
  }
  return clean;
}

export function presetFile(name, preset) {
  return {schema: 'pocket-studio-preset-v1', name: presetName(name), preset: validatePreset(preset)};
}

export function parsePreset(text) {
  if (typeof text !== 'string' || text.length > MAX_PRESET_BYTES) throw new RangeError('Preset file is too large');
  let value;
  try { value = JSON.parse(text); } catch { throw new RangeError('This is not a valid JSON preset'); }
  if (value?.schema !== 'pocket-studio-preset-v1') throw new RangeError('Choose a PocketPlasma preset file');
  return presetFile(value.name, value.preset);
}

export function validateLibrary(value) {
  if (!value || value.schema !== 'pocket-studio-library-v1' || !Array.isArray(value.entries)
      || value.entries.length > MAX_PRESETS) throw new RangeError('Invalid preset library');
  const ids = new Set();
  const entries = value.entries.map(entry => {
    if (!entry || typeof entry.id !== 'string' || !/^[a-zA-Z0-9_-]{1,80}$/.test(entry.id)
        || ids.has(entry.id) || !Number.isSafeInteger(entry.updatedAt) || entry.updatedAt < 0) {
      throw new RangeError('Invalid saved preset');
    }
    ids.add(entry.id);
    return {id: entry.id, name: presetName(entry.name), updatedAt: entry.updatedAt, preset: validatePreset(entry.preset)};
  });
  return {schema: 'pocket-studio-library-v1', entries};
}

export class PresetLibrary {
  #acceptedRaw;

  constructor(storage) {
    this.storage = storage;
    this.persisted = false;
    this.storageIssue = 'unavailable';
    this.entries = [];
    let text;
    try {
      if (!storage) return;
      text = storage.getItem(LIBRARY_KEY);
    } catch { return; }
    try {
      if (text !== null && typeof text !== 'string') throw new TypeError('Invalid stored library');
      this.entries = text === null ? [] : validateLibrary(JSON.parse(text)).entries;
      this.#acceptedRaw = text;
      this.persisted = true;
      this.storageIssue = null;
    } catch { this.storageIssue = 'invalid'; }
  }

  save(name, preset, {id = null, now = Date.now()} = {}) {
    const clean = presetName(name), validated = validatePreset(preset);
    if (!Number.isSafeInteger(now) || now < 0) throw new RangeError('Invalid preset timestamp');
    const index = id === null ? -1 : this.entries.findIndex(entry => entry.id === id);
    if (id !== null && index < 0) throw new RangeError('That saved preset no longer exists');
    if (index < 0 && this.entries.length >= MAX_PRESETS) throw new RangeError(`The library holds ${MAX_PRESETS} presets. Export or replace one first.`);
    if (id === null) {
      let suffix = 0;
      do { id = `preset-${now.toString(36)}-${suffix++}`; } while (this.entries.some(entry => entry.id === id));
    }
    const entry = {id, name: clean, updatedAt: now, preset: validated};
    if (index < 0) this.entries.push(entry);
    else this.entries[index] = entry;
    this.flush();
    return entry;
  }

  remove(id) {
    const index = this.entries.findIndex(entry => entry.id === id);
    if (index < 0) return null;
    const [entry] = this.entries.splice(index, 1);
    this.flush();
    return entry;
  }

  restore(entry) {
    if (this.entries.length >= MAX_PRESETS) {
      throw new RangeError(`The library is full (${MAX_PRESETS} presets). Export the deleted preset to keep it.`);
    }
    const restored = validateLibrary({schema: 'pocket-studio-library-v1', entries: [...this.entries, entry]});
    this.entries = restored.entries;
    this.flush();
  }

  flush() {
    const text = JSON.stringify(validateLibrary({schema: 'pocket-studio-library-v1', entries: this.entries}));
    this.persisted = false;
    // Unknown initial data and observed external changes never become an
    // overwrite permission. Keep local edits exportable until a fresh load.
    // The following read/write pair detects stale snapshots; it is not atomic.
    if (this.#acceptedRaw === undefined || this.storageIssue === 'conflict') return false;
    try {
      if (this.storage.getItem(LIBRARY_KEY) !== this.#acceptedRaw) {
        this.storageIssue = 'conflict';
        return false;
      }
    } catch { this.storageIssue = 'unavailable'; return false; }
    try {
      this.storage.setItem(LIBRARY_KEY, text);
      this.#acceptedRaw = text;
      this.persisted = true;
      this.storageIssue = null;
    } catch { this.storageIssue = 'write-failed'; }
    return this.persisted;
  }
}

export const DEMO_PATTERNS = Object.freeze({manual: 'Manual sliders', orbit: 'Slow orbit', figure8: 'Figure of eight', sway: 'Gentle sway'});

export function demoMotion(pattern, seconds, speed = 1) {
  if (!Object.hasOwn(DEMO_PATTERNS, pattern) || !Number.isFinite(seconds)
      || !Number.isFinite(speed) || speed < .25 || speed > 2) throw new RangeError('Invalid simulator pattern');
  const t = seconds * speed;
  let roll = 0, pitch = 0, yawRate = 0;
  if (pattern === 'orbit') {
    roll = 32 * Math.sin(t * .55); pitch = 26 * Math.cos(t * .55); yawRate = 110 * Math.sin(t * .27);
  } else if (pattern === 'figure8') {
    roll = 35 * Math.sin(t * .5); pitch = 28 * Math.sin(t); yawRate = 140 * Math.cos(t * .25);
  } else if (pattern === 'sway') {
    roll = 30 * Math.sin(t * .25); pitch = 18 * Math.sin(t * .17); yawRate = 75 * Math.sin(t * .35);
  }
  return {roll, pitch, yawRate, boot: false, touch: 0, shake: false};
}

export function download(name, blob) {
  const anchor = document.createElement('a'), url = URL.createObjectURL(blob);
  anchor.href = url; anchor.download = name;
  document.body.append(anchor); anchor.click(); anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
