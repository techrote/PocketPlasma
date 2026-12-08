import assert from 'node:assert/strict';
import test from 'node:test';
import {DEFAULT_MATRIX_LAYOUT, COMMISSIONING_PATTERNS, validateMatrixLayout,
  mapMatrixFrame, commissioningFrame, dimRgb} from '../web/pocket/led.mjs';

const numbered = () => Uint8Array.from({length: 192}, (_, byte) => {
  const pixel = Math.floor(byte / 3);
  return byte % 3 === 0 ? pixel : byte % 3 === 1 ? 255 - pixel : pixel * 3;
});
const pixelAt = rgb => Array.from({length: 64}, (_, index) => index).filter(index => rgb[index * 3] !== 0);

test('matrix default is identity and validation returns an independent canonical layout', () => {
  const frame = numbered(), mapped = mapMatrixFrame(frame);
  assert.deepEqual(mapped, frame);
  assert.notEqual(mapped, frame);
  const layout = validateMatrixLayout({rotation: 90, extra: 'not retained'});
  assert.deepEqual(layout, {rotation: 90, mirrorX: false, mirrorY: false, serpentine: false});
  assert.equal(DEFAULT_MATRIX_LAYOUT.rotation, 0);
  for (const bad of [null, [], 1, {rotation: '90'}, {rotation: 45}, {mirrorX: 1}, {mirrorY: null}, {serpentine: 'false'}]) {
    assert.throws(() => validateMatrixLayout(bad), RangeError);
  }
  assert.throws(() => mapMatrixFrame(new Uint8Array(191)), RangeError);
});

test('clockwise rotation and logical mirroring put the top-left pixel at documented corners', () => {
  const topLeft = commissioningFrame('pixel', 0);
  for (const [rotation, expected] of [[0, 0], [90, 7], [180, 63], [270, 56]]) {
    assert.deepEqual(pixelAt(mapMatrixFrame(topLeft, {rotation})), [expected]);
  }
  assert.deepEqual(pixelAt(mapMatrixFrame(topLeft, {mirrorX: true})), [7]);
  assert.deepEqual(pixelAt(mapMatrixFrame(topLeft, {mirrorY: true})), [56]);
  assert.deepEqual(pixelAt(mapMatrixFrame(topLeft, {mirrorX: true, rotation: 90})), [63]);
});

test('serpentine reverses odd wire rows after the logical orientation transform', () => {
  assert.deepEqual(pixelAt(mapMatrixFrame(commissioningFrame('pixel', 8), {serpentine: true})), [15]);
  assert.deepEqual(pixelAt(mapMatrixFrame(commissioningFrame('pixel', 15), {serpentine: true})), [8]);
  assert.deepEqual(pixelAt(mapMatrixFrame(commissioningFrame('pixel', 16), {serpentine: true})), [16]);
  assert.deepEqual(pixelAt(mapMatrixFrame(commissioningFrame('pixel', 1), {rotation: 90, serpentine: true})), [8]);
});

test('every layout is a lossless permutation and cannot amplify brightness or mix RGB channels', () => {
  const frame = numbered(), expected = Array.from({length: 64}, (_, index) => [...frame.slice(index * 3, index * 3 + 3)].join(',')).sort();
  for (const rotation of [0, 90, 180, 270]) for (const mirrorX of [false, true]) for (const mirrorY of [false, true]) for (const serpentine of [false, true]) {
    const layout = {rotation, mirrorX, mirrorY, serpentine}, mapped = mapMatrixFrame(frame, layout);
    const colors = Array.from({length: 64}, (_, index) => [...mapped.slice(index * 3, index * 3 + 3)].join(',')).sort();
    assert.deepEqual(colors, expected);
    assert.deepEqual(dimRgb(mapped), mapMatrixFrame(dimRgb(frame), layout));
    assert.ok(Math.max(...dimRgb(mapped)) <= 46);
  }
  assert.deepEqual(frame, numbered());
});

test('repeated rotations, mirrors and wire reversal round-trip the original frame', () => {
  const frame = numbered();
  let rotated = frame;
  for (let turn = 0; turn < 4; turn++) rotated = mapMatrixFrame(rotated, {rotation: 90});
  assert.deepEqual(rotated, frame);
  for (const layout of [{rotation: 180}, {mirrorX: true}, {mirrorY: true}, {serpentine: true}]) {
    assert.deepEqual(mapMatrixFrame(mapMatrixFrame(frame, layout), layout), frame);
  }
});

test('commissioning patterns use exact bounded indices, clear unused pixels and preserve output caps', () => {
  assert.equal(COMMISSIONING_PATTERNS.length, 6);
  assert.equal(commissioningFrame('off').some(Boolean), false);
  assert.deepEqual(pixelAt(commissioningFrame('pixel', 63)), [63]);
  assert.deepEqual(pixelAt(commissioningFrame('rows', 2)), [16, 17, 18, 19, 20, 21, 22, 23]);
  assert.deepEqual(pixelAt(commissioningFrame('columns', 2)), [2, 10, 18, 26, 34, 42, 50, 58]);
  for (let channel = 0; channel < 3; channel++) {
    const rgb = commissioningFrame('rgb', channel);
    assert.equal(rgb.filter(Boolean).length, 64);
    for (let byte = 0; byte < rgb.length; byte++) assert.equal(rgb[byte], byte % 3 === channel ? 255 : 0);
  }
  const even = commissioningFrame('checker', 0), odd = commissioningFrame('checker', 1);
  assert.equal(even.filter(Boolean).length, 96);
  for (let byte = 0; byte < 192; byte++) assert.equal(even[byte] + odd[byte], 255);
  for (const pattern of COMMISSIONING_PATTERNS) {
    const frame = commissioningFrame(pattern.id, pattern.maxIndex);
    assert.equal(frame.length, 192);
    assert.ok(Math.max(...dimRgb(frame)) <= 46);
    for (const index of [-1, .5, NaN, Infinity, pattern.maxIndex + 1]) {
      assert.throws(() => commissioningFrame(pattern.id, index), RangeError);
    }
  }
  assert.throws(() => commissioningFrame('toString'), RangeError);
});
