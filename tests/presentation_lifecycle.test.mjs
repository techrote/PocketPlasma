/* Actual pinned donor presentation functions plus the real staging adapter.
 * Worker delivery, animation callbacks and terminal parsing are deterministic
 * fixtures: these tests establish event ordering, not browser/GPU performance.
 */
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';
import {validMotion, validComposition, MOTION_TTL_MS} from '../web/pocket/render-contract.mjs';
import {sampleTerminalGrid} from '../web/pocket/terminal-sampling.mjs';

function emitter() {
  const listeners = new Map();
  return {
    addEventListener(name, listener) {
      if (!listeners.has(name)) listeners.set(name, []);
      listeners.get(name).push(listener);
    },
    emit(name, event) { for (const listener of listeners.get(name) ?? []) listener(event); },
  };
}

function presentationHost() {
  const document = {...emitter(), visibilityState: 'visible', activeElement: null, getElementById: () => null};
  const window = emitter(), messages = [], animation = [], writes = [], parsed = [], resized = [], timers = new Map();
  let now = 100, color = 0, nextTimer = 0;
  const worker = {...emitter(), postMessage: value => messages.push(structuredClone(value))};
  const cell = {isBgRGB: () => true, getBgColor: () => color};
  const terminal = {
    cols: 8, rows: 8, options: {},
    write(frame, done) { if (done) writes.push({frame, done}); },
    onResize: listener => resized.push(listener), onWriteParsed: listener => parsed.push(listener),
    buffer: {active: {viewportY: 0, getNullCell: () => cell, getLine: () => ({getCell: () => cell})}},
  };
  const context = vm.createContext({
    document, window, worker, terminal, terminalElement: {dataset: {}}, statusElement: {hidden: false},
    metrics: {presentedFrames: 0, receivedFrames: 0, droppedFrames: 0, terminalWriteMs: 0},
    runtimeReady: true, terminalWriting: false, liveResizing: false, latestFrame: null, presentationScheduled: false,
    visualMaximized: false, visualFixedDimensions: null, innerWidth: 1440,
    editingControlActive: () => false, setKeyboardOwnership() {}, fitTerminal() {},
    performance: {now: () => now}, requestAnimationFrame: callback => animation.push(callback), queueMicrotask,
    setTimeout(callback) { const id = ++nextTimer; timers.set(id, callback); return id; },
    clearTimeout: id => timers.delete(id), validMotion, validComposition, MOTION_TTL_MS, sampleTerminalGrid,
  });
  const donor = readFileSync(new URL('../vendor/plasmaterm/web/plasma-browser.js', import.meta.url), 'utf8');
  const start = donor.indexOf('function schedulePresentation()'), end = donor.indexOf('const worker = new Worker');
  assert.ok(start >= 0 && end > start, 'pinned donor presentation block must be present');
  vm.runInContext(donor.slice(start, end), context);
  // The donor's frame listener is registered before the appended adapter.
  worker.addEventListener('message', ({data}) => { if (data.type === 'frame') context.receiveFrame(data.frame); });
  vm.runInContext(readFileSync(new URL('../web/pocket/runtime-hook.js', import.meta.url), 'utf8')
    .replace(/^import .*;\s*$/gm, ''), context);
  const bridge = window.__pocketPlasmaBridge;
  return {
    context, bridge, messages,
    packet(rgb) {
      return {type: 'frame', frame: '\x1b[H\x1b[48;2;' + rgb.join(';') + 'm' +
        Array.from({length: terminal.rows}, () => ' '.repeat(terminal.cols)).join('\r\n') + '\x1b[0m',
      pocketFrameState: {columns: terminal.cols, lines: terminal.rows,
        geometryGeneration: messages.filter(message => message.type === 'resizeCommit').at(-1)?.pocketGeometryGeneration ?? 0,
        visibilityGeneration: messages.filter(message => message.type === 'pocketVisibility').at(-1).generation}};
    },
    deliver: packet => worker.emit('message', {data: packet}),
    resize(columns, rows) {
      terminal.cols = columns; terminal.rows = rows;
      for (const callback of resized) callback({cols: columns, rows});
      // The donor fit callback posts its geometry after terminal.resize fires.
      worker.postMessage({type: 'resizeCommit', columns, lines: rows});
    },
    visibility(value) { document.visibilityState = value; document.emit('visibilitychange', {}); },
    draw() { animation.shift()?.(now); return writes.length; },
    async completeWrite() {
      const item = writes.shift();
      if (!item) return false;
      const rgb = item.frame.match(/\x1b\[48;2;(\d+);(\d+);(\d+)m/).slice(1).map(Number);
      color = rgb[0] << 16 | rgb[1] << 8 | rgb[2];
      now += 16; item.done();
      for (const callback of parsed) callback();
      await Promise.resolve(); await Promise.resolve();
      return true;
    },
    acknowledgements: () => messages.filter(message => message.type === 'framePresented').length,
  };
}

const OLD = [255, 0, 0], FRESH = [0, 0, 255];
async function renderedHost() {
  const host = presentationHost();
  host.deliver(host.packet(FRESH)); assert.equal(host.draw(), 1); await host.completeWrite();
  assert.equal(host.bridge.capture().validPixels, 64);
  return host;
}
function pendingCapture(host) {
  const resolved = [];
  const promise = host.bridge.captureAsync().then(frame => { resolved.push(frame); return frame; });
  return {promise, resolved};
}
async function completeFreshCapture(host, pending, pixels) {
  host.deliver(host.packet(FRESH)); assert.equal(host.draw(), 1); await host.completeWrite();
  const frame = await pending.promise;
  assert.equal(frame.validPixels, pixels);
  assert.deepEqual([...frame.rgb.slice(0, 3)], FRESH);
  assert.deepEqual([...host.bridge.sampleLed().slice(0, 3)], FRESH);
}

test('queued and late old-geometry frames are acknowledged without satisfying resized capture', async () => {
  const host = await renderedHost(), old = host.packet(OLD);
  host.deliver(old); host.resize(4, 8);
  const pending = pendingCapture(host), before = host.acknowledgements();
  assert.equal(host.draw(), 0, 'resize must discard the queued old-size frame before writing');
  host.deliver(old); // An older worker post can still arrive after the resize.
  assert.equal(host.draw(), 0);
  assert.equal(host.acknowledgements(), before + 1);
  assert.equal(host.bridge.capture(), null);
  assert.equal(pending.resolved.length, 0);
  await completeFreshCapture(host, pending, 32);
  assert.equal(host.context.metrics.droppedFrames, 2);
});

test('an old write already parsing at resize cannot satisfy capture after it completes', async () => {
  const host = await renderedHost();
  host.deliver(host.packet(OLD)); assert.equal(host.draw(), 1);
  host.resize(4, 8);
  const pending = pendingCapture(host), before = host.acknowledgements();
  await host.completeWrite();
  assert.equal(host.acknowledgements(), before + 1);
  assert.equal(host.bridge.capture(), null);
  assert.equal(host.bridge.sampleLed(), null);
  assert.equal(pending.resolved.length, 0);
  await completeFreshCapture(host, pending, 32);
});

test('returning to the previous dimensions does not make an earlier posted frame current again', async () => {
  const host = await renderedHost(), posted = host.packet(OLD);
  host.resize(4, 8); host.resize(8, 8);
  const pending = pendingCapture(host), before = host.acknowledgements();
  host.deliver(posted);
  assert.equal(host.draw(), 0);
  assert.equal(host.acknowledgements(), before + 1);
  assert.equal(pending.resolved.length, 0);
  await completeFreshCapture(host, pending, 64);
});

test('a posted frame from before a complete hide/show cycle cannot become a fresh capture', async () => {
  const host = await renderedHost(), posted = host.packet(OLD);
  host.visibility('hidden'); host.visibility('visible');
  const pending = pendingCapture(host), before = host.acknowledgements();
  host.deliver(posted);
  assert.equal(host.draw(), 0);
  assert.equal(host.acknowledgements(), before + 1);
  assert.equal(pending.resolved.length, 0);
  assert.equal(host.bridge.sampleLed(), null);
  await completeFreshCapture(host, pending, 64);
});

test('a real donor write callback cannot revive capture or readiness after fatal shutdown', async () => {
  const host = await renderedHost();
  host.deliver(host.packet(OLD)); assert.equal(host.draw(), 1);
  const pending = pendingCapture(host);
  host.deliver({type: 'error', message: 'fixture fatal renderer error'});
  assert.equal(await pending.promise, null);
  await host.completeWrite();
  host.visibility('hidden'); host.visibility('visible');
  assert.equal(host.bridge.ready, false);
  assert.equal(host.bridge.diagnostics().lifecycle.state, 'failed');
  assert.equal(host.bridge.capture(), null);
  assert.equal(host.bridge.sampleLed(), null);
  assert.equal(await host.bridge.captureAsync(), null);
});
