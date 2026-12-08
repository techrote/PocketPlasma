import test from 'node:test';
import assert from 'node:assert/strict';
import {MatrixCompanion, MATRIX_LAYOUT_KEY, MATRIX_TEST_MS} from '../web/pocket/companion.mjs';
import {DEFAULT_MATRIX_LAYOUT, dimRgb, mapMatrixFrame} from '../web/pocket/led.mjs';

const storage = () => {
  const values = new Map();
  return {getItem: key => values.get(key) ?? null, setItem: (key, value) => values.set(key, value)};
};

test('matrix setup persists independently and never persists an active light test', () => {
  const disk = storage(), setup = new MatrixCompanion(disk);
  disk.setItem('pocket-studio-v2', 'artistic settings retained');
  setup.setLayout({rotation: 90, mirrorX: true, mirrorY: false, serpentine: true});
  setup.start('pixel', 17, 100);
  const restored = new MatrixCompanion(disk);
  assert.deepEqual(restored.layout, setup.layout);
  assert.equal(restored.active, false);
  assert.equal(disk.getItem('pocket-studio-v2'), 'artistic settings retained');
  assert.equal(JSON.parse(disk.getItem(MATRIX_LAYOUT_KEY)).test, undefined);
});

test('matrix test expires at five seconds and stop/layout changes cancel it immediately', () => {
  const setup = new MatrixCompanion(null);
  setup.start('rows', 3, 500);
  assert.equal(setup.sample(500).remainingMs, MATRIX_TEST_MS);
  assert.equal(setup.sample(500 + MATRIX_TEST_MS - 1).remainingMs, 1);
  assert.equal(setup.sample(500 + MATRIX_TEST_MS), null);
  assert.equal(setup.active, false);
  setup.start('pixel', 0, 10000);
  assert.throws(() => setup.sample(9999));
  assert.equal(setup.stop(), true);
  assert.equal(setup.sample(10001), null);
  setup.start('rgb', 2, 11000);
  setup.setLayout(DEFAULT_MATRIX_LAYOUT);
  assert.equal(setup.active, false);
});

test('bad saved layouts fall back safely and unavailable storage keeps the local setup', () => {
  const disk = storage(); disk.setItem(MATRIX_LAYOUT_KEY, '{corrupt');
  assert.deepEqual(new MatrixCompanion(disk).layout, DEFAULT_MATRIX_LAYOUT);
  const setup = new MatrixCompanion({getItem: () => null, setItem() { throw new Error('Quota'); }});
  setup.setLayout({...DEFAULT_MATRIX_LAYOUT, rotation: 270});
  assert.equal(setup.layout.rotation, 270);
  assert.equal(setup.persisted, false);
  assert.throws(() => setup.setLayout({...DEFAULT_MATRIX_LAYOUT, rotation: 45}));
  assert.equal(setup.layout.rotation, 270);
});

test('commissioning output still passes through unchanged host brightness caps', () => {
  const setup = new MatrixCompanion(null);
  setup.setLayout({rotation: 270, mirrorX: true, mirrorY: true, serpentine: true});
  for (const [pattern, index] of [['pixel', 63], ['rows', 7], ['columns', 0], ['rgb', 1], ['checker', 1], ['off', 0]]) {
    setup.start(pattern, index, 0);
    const output = dimRgb(mapMatrixFrame(setup.sample(1).rgb, setup.layout));
    assert.equal(output.length, 192);
    assert.ok(Math.max(...output) <= 46);
  }
  assert.throws(() => setup.start('pixel', 64, 0));
  assert.throws(() => setup.start('unknown', 0, 0));
  assert.throws(() => setup.start('pixel', 0, Infinity));
});
