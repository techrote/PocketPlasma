import {DEFAULT_MATRIX_LAYOUT, validateMatrixLayout, commissioningFrame} from './led.mjs';

export const MATRIX_LAYOUT_KEY = 'pocket-matrix-layout-v1';
export const MATRIX_TEST_MS = 5000;

// Board layout belongs to this browser/device setup, independently of artistic
// presets. Opening a composition or motion file must never start a light test.
export class MatrixCompanion {
  constructor(storage) {
    this.storage = storage; this.persisted = Boolean(storage); this.test = null;
    this.layout = validateMatrixLayout(DEFAULT_MATRIX_LAYOUT);
    try {
      const saved = storage?.getItem(MATRIX_LAYOUT_KEY);
      if (saved) {
        const value = JSON.parse(saved);
        if (value.schema !== MATRIX_LAYOUT_KEY) throw new RangeError('Unknown matrix layout');
        this.layout = validateMatrixLayout(value.layout);
      }
    } catch { this.persisted = false; }
  }

  setLayout(value) {
    const layout = validateMatrixLayout(value);
    this.stop(); this.layout = layout;
    try {
      if (!this.storage) throw new Error('Local storage unavailable');
      this.storage.setItem(MATRIX_LAYOUT_KEY, JSON.stringify({schema: MATRIX_LAYOUT_KEY, layout}));
      this.persisted = true;
    } catch { this.persisted = false; }
    return {...this.layout};
  }

  start(pattern, index, now) {
    if (!Number.isFinite(now) || now < 0 || !Number.isFinite(now + MATRIX_TEST_MS)) throw new RangeError('Invalid matrix test clock');
    const rgb = commissioningFrame(pattern, index);
    this.test = {pattern, index, started: now, deadline: now + MATRIX_TEST_MS, rgb};
  }

  get active() { return this.test !== null; }

  sample(now) {
    if (!Number.isFinite(now) || now < 0) throw new RangeError('Invalid matrix test clock');
    if (!this.test) return null;
    if (now < this.test.started) throw new RangeError('Matrix test time must increase');
    if (now >= this.test.deadline) { this.stop(); return null; }
    return {...this.test, remainingMs: this.test.deadline - now};
  }

  stop() { const active = this.active; this.test = null; return active; }
}
