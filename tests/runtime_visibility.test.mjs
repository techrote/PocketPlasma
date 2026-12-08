/* Exercise the real staging adapter with a deterministic terminal/event host.
 * Browser visibility and terminal parsing are simulated here; the independent
 * browser regression uses real Pyodide/xterm and labels its visibility driver.
 */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';
import { MOTION_TTL_MS, validComposition, validMotion } from '../web/pocket/render-contract.mjs';
import { sampleTerminalGrid } from '../web/pocket/terminal-sampling.mjs';

function events() {
  const listeners = new Map();
  return {
    addEventListener(name, listener) {
      if (!listeners.has(name)) listeners.set(name, []);
      listeners.get(name).push(listener);
    },
    emit(name, event = {}) { for (const listener of listeners.get(name) ?? []) listener(event); },
  };
}

function browserAdapter() {
  const document = { ...events(), visibilityState: 'visible', activeElement: null,
    getElementById: () => null };
  const window = events(), messages = [], donorFrames = [], writeListeners = [], resizeListeners = [];
  const worker = { ...events(), postMessage: value => messages.push(structuredClone(value)) };
  let now = 100, nextTimer = 0;
  const timers = new Map();
  const cell = { isBgRGB: () => true, getBgColor: () => 0x204060 };
  const terminal = {
    cols: 8, rows: 8, options: {}, write() {},
    onWriteParsed: listener => writeListeners.push(listener),
    onResize: listener => resizeListeners.push(listener),
    buffer: { active: { viewportY: 0, getNullCell: () => cell,
      getLine: () => ({ getCell: () => cell }) } },
  };
  const context = vm.createContext({
    document, window, worker, terminal, terminalElement: { dataset: {} },
    metrics: { presentedFrames: 1, receivedFrames: 1, droppedFrames: 0, terminalWriteMs: 1 },
    runtimeReady: true, terminalWriting: false, liveResizing: false, latestFrame: null,
    visualMaximized: false, visualFixedDimensions: null, innerWidth: 1440,
    editingControlActive: () => false, setKeyboardOwnership() {}, fitTerminal() {},
    receiveFrame(frame) { donorFrames.push(frame); context.latestFrame = frame; context.metrics.receivedFrames++; },
    performance: { now: () => now }, queueMicrotask,
    setTimeout(callback) { const id = ++nextTimer; timers.set(id, callback); return id; },
    clearTimeout: id => timers.delete(id),
    validComposition, validMotion, MOTION_TTL_MS, sampleTerminalGrid,
  });
  const source = readFileSync(new URL('../web/pocket/runtime-hook.js', import.meta.url), 'utf8')
    .replace(/^import .*;\s*$/gm, '');
  vm.runInContext(source, context);
  return {
    bridge: window.__pocketPlasmaBridge, context, document, window, worker, messages, donorFrames,
    pendingTimers: () => timers.size,
    visibility(visible) {
      document.visibilityState = visible ? 'visible' : 'hidden';
      document.emit('visibilitychange');
    },
    receive: frame => context.receiveFrame(frame),
    beginWrite() { context.terminalWriting = true; },
    async finishFrame() {
      context.terminalWriting = false;
      context.metrics.presentedFrames++;
      now += 100;
      for (const listener of writeListeners) listener();
      await Promise.resolve();
      await Promise.resolve();
    },
  };
}

test('hiding discards queued and late frames with pause-before-ack ordering', async () => {
  const host = browserAdapter();
  await host.finishFrame();
  assert.equal(host.bridge.sampleLed().length, 192);
  host.receive('queued frame');
  const before = host.messages.length;
  host.visibility(false);
  assert.deepEqual(host.messages.slice(before), [
    { type: 'pocketVisibility', visible: false, generation: 2 }, { type: 'framePresented' },
  ]);
  assert.equal(host.context.latestFrame, null);
  assert.equal(host.bridge.sampleLed(), null);
  assert.equal(host.bridge.capture(), null);
  assert.equal(await host.bridge.captureAsync(), null);
  assert.equal(host.pendingTimers(), 0);
  assert.equal(host.bridge.motion({ x: 1, y: 0, twist: 0, magnitude: 1 }), false);
  host.receive('late frame');
  assert.deepEqual(host.donorFrames, ['queued frame']);
  assert.equal(host.context.metrics.receivedFrames, 3);
  assert.equal(host.context.metrics.droppedFrames, 2);
  assert.deepEqual(host.messages.at(-1), { type: 'framePresented' });
});

test('visibility recovery waits for a new complete frame beyond an older in-flight write', async () => {
  const host = browserAdapter();
  await host.finishFrame();
  host.beginWrite();
  const pending = host.bridge.captureAsync();
  assert.equal(host.pendingTimers(), 1);
  host.visibility(false);
  assert.equal(await pending, null);
  assert.equal(host.pendingTimers(), 0);
  host.visibility(true);
  assert.equal(host.bridge.capture(), null);
  await host.finishFrame(); // This write began before the hide/show transition.
  assert.equal(host.bridge.capture(), null);
  assert.equal(host.bridge.sampleLed(), null);
  const freshCapture = host.bridge.captureAsync();
  await host.finishFrame();
  const frame = await freshCapture;
  assert.equal(frame.validPixels, 64);
  assert.equal(frame.rgb.length, 192);
  assert.equal(host.bridge.sampleLed().length, 192);
});

test('page lifecycle pauses independently and cannot clear a fatal renderer error', async () => {
  const host = browserAdapter();
  await host.finishFrame();
  host.window.emit('pagehide');
  host.visibility(true);
  assert.equal(host.messages.at(-1).visible, false);
  host.window.emit('pageshow');
  assert.deepEqual(host.messages.at(-1), { type: 'pocketVisibility', visible: true, generation: 3 });
  host.worker.emit('message', { data: { type: 'controlError', message: 'rejected input' } });
  assert.equal(host.bridge.ready, true);
  host.worker.emit('message', { data: { type: 'error', message: 'x'.repeat(500) } });
  assert.equal(host.bridge.ready, false);
  assert.equal(host.bridge.diagnostics().lifecycle.state, 'failed');
  assert.equal(host.bridge.diagnostics().fatalError.length, 240);
  assert.equal(host.bridge.diagnostics().controlErrors, 1);
  const atFailure = host.messages.length;
  host.visibility(false);
  host.visibility(true);
  host.window.emit('pageshow');
  assert.equal(host.messages.length, atFailure);
  assert.equal(host.bridge.command('next'), false);
  assert.equal(host.bridge.composition(0, 1, 1), false);
  assert.equal(host.bridge.motion({ x: 0, y: 0, twist: 0, magnitude: 0 }), false);
  assert.equal(await host.bridge.captureAsync(), null);
  // Only the donor's explicit ready lifecycle can establish a fresh runtime.
  host.context.runtimeReady = true;
  host.worker.emit('message', { data: { type: 'ready' } });
  assert.equal(host.bridge.diagnostics().lifecycle.state, 'ready');
  assert.deepEqual(host.messages.at(-1), { type: 'pocketVisibility', visible: true, generation: 5 });
  assert.equal(host.bridge.capture(), null);
  await host.finishFrame();
  assert.equal(host.bridge.capture().validPixels, 64);
});
