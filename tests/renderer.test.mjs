import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';
import {MotionLease, validMotion, validComposition} from '../web/pocket/render-contract.mjs';
import {ansiPalette, backgroundRgb, sampleTerminalGrid} from '../web/pocket/terminal-sampling.mjs';
import {smoothRgb, paintPreview} from '../web/pocket/led.mjs';

function clock() {
  let now = 0, sequence = 0;
  const timers = new Map();
  return {
    now: () => now,
    schedule: (callback, delay) => { const id = ++sequence; timers.set(id, {at: now + delay, callback}); return id; },
    cancel: id => timers.delete(id),
    size: () => timers.size,
    advance(time) {
      now = time;
      for (const [id, timer] of [...timers]) if (timer.at <= now) { timers.delete(id); timer.callback(); }
    },
  };
}

test('motion lease uses one timer and expires from the last valid refresh', () => {
  const timer = clock();
  let expirations = 0;
  const lease = new MotionLease(() => expirations++, timer);
  lease.renew();
  timer.advance(500); lease.renew();
  assert.equal(timer.size(), 1);
  timer.advance(750); assert.equal(expirations, 0);
  timer.advance(1249); assert.equal(expirations, 0);
  timer.advance(1250); assert.equal(expirations, 1);
  assert.equal(timer.size(), 0);
  timer.advance(5000); assert.equal(expirations, 1);
  lease.renew(); lease.close();
  timer.advance(6000); assert.equal(expirations, 1);
  assert.equal(timer.size(), 0);
});

test('worker expiry, command and composition wiring enforce the typed boundary', () => {
  const timer = clock(), messages = [], motions = [], commands = [], compositions = [];
  let listener, flushes = 0, loops = 0;
  const source = readFileSync(new URL('../web/pocket/worker-hook.js', import.meta.url), 'utf8')
    .replace(/^import .*;\s*$/m, '');
  const context = {
    MotionLease: class extends MotionLease { constructor(expire) { super(expire, timer); } },
    validMotion, validComposition,
    runtime: {
      pocket_set_motion: (...values) => motions.push(values),
      pocket_set_composition: (...values) => compositions.push(values),
      pocket_command: key => commands.push(key),
    },
    self: {addEventListener: (_, fn) => { listener = fn; }, postMessage: data => messages.push(data)},
    flushRuntimeState: () => flushes++,
    frameLoop: () => ++loops,
    offerFrame: frame => frame,
    postMetrics: () => context.self.postMessage({type: 'metrics', metrics: {producedFps: 4}}),
    metricsWindowStarted: -20000, producedFrames: 5, computeTotal: 999,
    running: false, renderPaused: false, pendingFrame: null,
    performance: {now: timer.now},
  };
  vm.runInNewContext(source, context);
  const send = data => listener({data});
  send({type: 'pocketMotion', motion: {x: 1, y: 0, twist: -.5, magnitude: 1}});
  timer.advance(700);
  send({type: 'pocketMotion', motion: {x: 0, y: 0, twist: 0, magnitude: -1}});
  timer.advance(750);
  assert.deepEqual(motions, [[1, 0, -.5, 1], [0, 0, 0, 0]]);
  assert.equal(messages[0].type, 'pocketMotionExpired');
  send({type: 'pocketCommand', key: 'I'});
  send({type: 'pocketCommand', key: 'I'});
  send({type: 'pocketCommand', key: 'Q'});
  assert.deepEqual(commands, ['I', 'I']);
  assert.equal(flushes, 2);
  send({type: 'pocketComposition', mode: 11, intensity: 2, scale: .5});
  send({type: 'pocketComposition', mode: 12, intensity: 2, scale: .5});
  assert.deepEqual(compositions, [[11, 2, .5]]);
  timer.advance(10000);
  assert.equal(context.frameLoop(), 1);
  assert.equal(context.metricsWindowStarted, 10000);
  assert.equal(context.producedFrames, 0);
  assert.equal(context.computeTotal, 0);
  context.producedFrames = 4;
  for (let index = 0; index < 4; index++) assert.equal(context.offerFrame('ansi'), 'ansi');
  context.postMetrics(11000);
  const metrics = messages.at(-1).metrics;
  assert.equal(metrics.metricsWindowMs, 1000);
  assert.equal(metrics.metricsWindowFrames, 4);
  assert.equal(metrics.producedFramesTotal, 4);
  assert.equal(metrics.producedFps, 4);
  // Resize messages received during async Python startup are ignored by the
  // donor. They must not stamp the first start-sized frame as a different grid.
  context.runtime = null;
  send({type: 'start', columns: 32, lines: 24});
  send({type: 'resizeCommit', columns: 64, lines: 40, pocketGeometryGeneration: 1});
  context.self.postMessage({type: 'frame', frame: 'startup fixture'});
  assert.deepEqual(structuredClone(messages.at(-1).pocketFrameState),
    {columns: 32, lines: 24, geometryGeneration: 0, visibilityGeneration: 0});
});

test('transient controls reject non-finite, negative magnitude and out-of-range fields', () => {
  const neutral = {x: 0, y: 0, twist: 0, magnitude: 0};
  assert.equal(validMotion(neutral), true);
  for (const key of Object.keys(neutral)) for (const value of [NaN, Infinity, -Infinity, 1.001, '0', null, true]) {
    assert.equal(validMotion({...neutral, [key]: value}), false, `${key}:${value}`);
  }
  assert.equal(validMotion({...neutral, magnitude: -.1}), false);
  assert.equal(validComposition(0, 0, .5), true);
  assert.equal(validComposition(11, 2, 2), true);
  for (const args of [[-1, 1, 1], [12, 1, 1], [true, 1, 1], [1.5, 1, 1], [0, NaN, 1], [0, 1, 0], [0, 1, 2.1]]) {
    assert.equal(validComposition(...args), false);
  }
});

function terminal(columns, rows, pixel, {viewportY = 0, theme = {}} = {}) {
  const reusable = {color: 0, isBgRGB: () => true, getBgColor() { return this.color; }};
  let reads = 0, recycled = 0;
  return {
    cols: columns, rows, options: {theme}, reads: () => reads, recycled: () => recycled,
    buffer: {active: {
      viewportY, getNullCell: () => reusable,
      getLine: y => ({getCell(x, cell) {
        reads++;
        const color = pixel(x, y);
        if (color === null) return undefined;
        if (cell === reusable) recycled++;
        cell.color = color;
        return cell;
      }}),
    }},
  };
}

test('terminal sampling reads backgrounds, recognizes public color modes and honors palette overrides', () => {
  const cell = {isBgRGB: () => true, getBgColor: () => 0x123456, getFgColor: () => { throw Error('foreground read'); }};
  assert.equal(backgroundRgb(cell), 0x123456);
  assert.equal(backgroundRgb({isBgPalette: () => true, getBgColor: () => 196}), 0xff0000);
  assert.equal(backgroundRgb({isBgPalette: () => true, getBgColor: () => 255}), 0xeeeeee);
  assert.equal(backgroundRgb({getBgColorMode: () => 0x3000000, getBgColor: () => 0}), 0);
  assert.equal(backgroundRgb({getBgColorMode: () => 0, getBgColor: () => 0}), null);
  assert.equal(backgroundRgb({isBgRGB: () => true, getBgColor: () => 0x1000000}), null);
  const palette = ansiPalette({red: '#123', extendedAnsi: ['#112233']});
  assert.equal(backgroundRgb({isBgPalette: () => true, getBgColor: () => 1}, palette), 0x112233);
  assert.equal(backgroundRgb({isBgPalette: () => true, getBgColor: () => 16}, palette), 0x112233);
});

test('filtered matrix samples average a checkerboard in linear light instead of aliasing to one color', () => {
  const display = terminal(16, 16, (x, y) => (x + y) % 2 ? 0xffffff : 0);
  const nearest = sampleTerminalGrid(display, 8, 8);
  const filtered = sampleTerminalGrid(display, 8, 8, {filtered: true});
  assert.equal(new Set(nearest.rgb).size, 1);
  assert.equal(nearest.rgb[0], 0);
  assert.equal(new Set(filtered.rgb).size, 1);
  assert.equal(filtered.rgb[0], 188);
  assert.equal(filtered.inspectedCells, 256);
  assert.equal(display.reads(), display.recycled());
});

test('capture preserves exact cell colors and rejects partially reflowed buffers', () => {
  const display = terminal(2, 2, (x, y) => (x << 16) | (y << 8) | 17, {viewportY: 5});
  const result = sampleTerminalGrid(display, 2, 2);
  assert.deepEqual([...result.rgb], [0, 5, 17, 1, 5, 17, 0, 6, 17, 1, 6, 17]);
  assert.equal(sampleTerminalGrid(terminal(8, 8, (x, y) => y < 3 ? 0 : null), 8, 8), null);
  assert.equal(sampleTerminalGrid(terminal(8, 8, (x, y) => y < 4 ? 0 : null), 8, 8), null);
  assert.equal(sampleTerminalGrid(terminal(8, 8, (x, y) => x === 7 && y === 7 ? null : 0), 8, 8), null);
  // Each filtered output has other valid taps, but a missing contributor still
  // means this is not a complete sample of the selected source cells.
  assert.equal(sampleTerminalGrid(terminal(16, 16, (x, y) => x === 0 && y === 0 ? null : 0), 8, 8, {filtered: true}), null);
});

test('matrix sampling has a fixed 1024-cell cost ceiling even on a large terminal', () => {
  const display = terminal(10000, 10000, () => 0x987654);
  const result = sampleTerminalGrid(display, 8, 8, {filtered: true});
  assert.equal(result.inspectedCells, 1024);
  assert.deepEqual([...result.rgb.slice(0, 3)], [0x98, 0x76, 0x54]);
  assert.throws(() => sampleTerminalGrid(display, 321, 8), RangeError);
  assert.throws(() => sampleTerminalGrid(display, 8, 241), RangeError);
});

test('LED smoothing is bounded, does not mutate either frame and handles endpoints', () => {
  const a = new Uint8Array(192), b = new Uint8Array(192).fill(255);
  assert.deepEqual(smoothRgb(a, b, 0), a);
  assert.deepEqual(smoothRgb(a, b, 1), b);
  assert.equal(smoothRgb(a, b, .5)[0], 188);
  assert.equal(a[0], 0); assert.equal(b[0], 255);
  assert.notEqual(smoothRgb(null, b), b);
  assert.throws(() => smoothRgb(a, b, 1.1), RangeError);
  assert.throws(() => smoothRgb(a, new Uint8Array(3)), RangeError);
});

test('painting the matrix does not resize and clear an already-sized canvas every frame', () => {
  let resizes = 0, painted = 0;
  const canvas = {
    get width() { return 8; }, set width(value) { resizes++; },
    get height() { return 8; }, set height(value) { resizes++; },
    getContext: () => ({createImageData: () => ({data: new Uint8ClampedArray(256)}), putImageData: () => painted++}),
  };
  paintPreview(canvas, new Uint8Array(192));
  assert.equal(resizes, 0); assert.equal(painted, 1);
});
