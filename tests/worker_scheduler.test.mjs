/* Execute the pinned donor scheduler plus real staging hook in a deterministic
 * worker realm. The clock and Python runtime boundary are simulated; no browser,
 * GPU or actual field-performance result is implied by these scheduling checks.
 */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';
import { MotionLease, validComposition, validMotion } from '../web/pocket/render-contract.mjs';

function deterministicClock() {
  let now = 0, nextId = 0;
  const pending = new Map();
  return {
    now: () => now,
    consume: milliseconds => { now += milliseconds; },
    schedule: (callback, delay) => {
      const id = ++nextId;
      pending.set(id, { callback, at: now + Math.max(0, delay) });
      return id;
    },
    cancel: id => pending.delete(id),
    pending: () => pending.size,
    async advance(milliseconds) {
      const target = now + milliseconds;
      for (let turns = 0; ; turns++) {
        if (turns > 10000) throw new Error('scheduler stopped yielding bounded work');
        const [id, timer] = [...pending].sort((a, b) => a[1].at - b[1].at)[0] ?? [];
        if (!timer || timer.at > target) break;
        now = Math.max(now, timer.at);
        pending.delete(id);
        timer.callback();
        // Allow the real async donor loop to resume and schedule its next yield.
        await Promise.resolve();
        await Promise.resolve();
      }
      now = Math.max(now, target);
    },
  };
}

function scheduler({ initialized = true } = {}) {
  const clock = deterministicClock(), messages = [], listeners = [], motions = [];
  let steps = 0, columns = 32, rows = 24, fps = 60, latest = null, loop;
  const runtime = {
    step() { steps++; clock.consume(1); return latest = `${steps}:${columns}x${rows}`; },
    frame_interval_ms: () => 1000 / fps,
    metrics_json: () => JSON.stringify({ columns, rows, fps }),
    consume_persistence_text: () => null,
    consume_lut_state_json: () => null,
    set_size(x, y) { columns = x; rows = y; },
    set_fps(value) { fps = value; },
    pocket_set_motion: (...values) => motions.push(values),
    pocket_set_composition() {},
    pocket_command() {},
  };
  const context = vm.createContext({
    performance: { now: clock.now }, setTimeout: clock.schedule, clearTimeout: clock.cancel,
    self: { postMessage: value => messages.push(structuredClone(value)),
      addEventListener: (name, callback) => { if (name === 'message') listeners.push(callback); } },
    MotionLease: class extends MotionLease { constructor(expire) { super(expire, clock); } },
    validMotion, validComposition, fixtureRuntime: runtime,
  });
  const withoutImports = path => readFileSync(new URL(path, import.meta.url), 'utf8').replace(/^import .*;\s*$/gm, '');
  vm.runInContext(withoutImports('../vendor/plasmaterm/web/plasma-worker.js') + '\n' +
                  withoutImports('../web/pocket/worker-hook.js'), context);
  if (initialized) vm.runInContext('runtime = fixtureRuntime;', context);
  return {
    clock, messages, motions,
    steps: () => steps,
    latest: () => latest,
    frames: () => messages.filter(message => message.type === 'frame'),
    initialize() { vm.runInContext('runtime = fixtureRuntime;', context); },
    state: () => structuredClone(vm.runInContext('({running,renderPaused,hostReady,pendingFrame,coalescedFrames})', context)),
    send(data) { for (const listener of listeners) listener({ data }); },
    start() { loop = vm.runInContext('running = true; frameLoop();', context); },
    async stop() {
      vm.runInContext('running = false;', context);
      await clock.advance(2000);
      await loop;
    },
  };
}

test('an unresponsive presentation host retains only one newest pending frame', async () => {
  const worker = scheduler();
  worker.start();
  try {
    await worker.clock.advance(5000);
    assert.ok(worker.steps() >= 290);
    assert.equal(worker.frames().length, 1);
    assert.equal(worker.state().pendingFrame, worker.latest());
    assert.equal(worker.state().coalescedFrames, worker.steps() - 2);
    const newest = worker.latest();
    worker.send({ type: 'framePresented' });
    assert.equal(worker.frames().length, 2);
    assert.equal(worker.frames().at(-1).frame, newest);
    assert.equal(worker.state().pendingFrame, null);
    assert.equal(worker.state().hostReady, false);
    await worker.clock.advance(17);
    assert.equal(worker.state().pendingFrame, worker.latest());
  } finally { await worker.stop(); }
});

test('visibility and resize pauses remain independent through repeated transitions', async () => {
  const worker = scheduler();
  worker.start();
  try {
    for (let index = 0; index < 50; index++) {
      await worker.clock.advance(40);
      worker.send({ type: 'pocketVisibility', visible: false });
      const pausedAt = worker.steps(), posted = worker.frames().length;
      assert.equal(worker.state().pendingFrame, null);
      worker.send({ type: 'framePresented' });
      worker.send({ type: 'resizePause' });
      const columns = 48 + index % 5;
      // A geometry commit while hidden must not restart field computation.
      worker.send({ type: 'resizeCommit', columns, lines: 28 });
      await worker.clock.advance(200);
      assert.equal(worker.steps(), pausedAt);
      assert.equal(worker.frames().length, posted);
      worker.send({ type: 'resizePause' });
      // Likewise, becoming visible cannot end a separate ongoing resize.
      worker.send({ type: 'pocketVisibility', visible: true });
      await worker.clock.advance(200);
      assert.equal(worker.steps(), pausedAt);
      assert.equal(worker.state().renderPaused, true);
      worker.send({ type: 'resizeCommit', columns, lines: 28 });
      await worker.clock.advance(20);
      assert.ok(worker.steps() > pausedAt && worker.steps() <= pausedAt + 2,
        'recovery produces current frames without replaying missed intervals');
      assert.match(worker.frames().at(-1).frame, new RegExp(`:${columns}x28$`));
      worker.send({ type: 'framePresented' });
    }
  } finally { await worker.stop(); }
});

test('hidden motion is neutralized immediately and its existing lease still expires', async () => {
  const worker = scheduler();
  worker.start();
  try {
    const motion = { x: 1, y: -1, twist: .5, magnitude: 1 };
    worker.send({ type: 'pocketMotion', motion });
    await worker.clock.advance(100);
    worker.send({ type: 'pocketVisibility', visible: false });
    const pausedAt = worker.steps();
    assert.deepEqual(worker.motions, [[1, -1, .5, 1], [0, 0, 0, 0]]);
    await worker.clock.advance(600);
    worker.send({ type: 'pocketMotion', motion });
    // An invalid visibility payload cannot unlock the hidden renderer either.
    for (const visible of [1, 'true', null, undefined]) worker.send({ type: 'pocketVisibility', visible });
    assert.equal(worker.state().renderPaused, true);
    assert.equal(worker.motions.length, 2);
    await worker.clock.advance(100);
    assert.equal(worker.steps(), pausedAt);
    assert.deepEqual(worker.motions.at(-1), [0, 0, 0, 0]);
    assert.equal(worker.messages.filter(message => message.type === 'pocketMotionExpired').length, 1);
    worker.send({ type: 'pocketVisibility', visible: true });
    const resumed = worker.messages.filter(message => message.type === 'pocketRenderState').at(-1);
    assert.equal(resumed.producedFramesAtChange, pausedAt);
    await worker.clock.advance(20);
    assert.ok(worker.steps() > pausedAt && worker.steps() <= pausedAt + 2);
  } finally { await worker.stop(); }
});

test('visibility survives cold startup and never restarts a stopped loop', async () => {
  const worker = scheduler({ initialized: false });
  worker.send({ type: 'pocketVisibility', visible: false });
  worker.initialize();
  worker.start();
  try {
    await worker.clock.advance(500);
    assert.equal(worker.steps(), 0);
    assert.equal(worker.frames().length, 0);
    worker.send({ type: 'pocketVisibility', visible: true });
    await worker.clock.advance(20);
    assert.ok(worker.steps() >= 1 && worker.steps() <= 2);
  } finally { await worker.stop(); }
  const stoppedAt = worker.steps();
  worker.send({ type: 'pocketVisibility', visible: false });
  worker.send({ type: 'resizeCommit', columns: 40, lines: 30 });
  worker.send({ type: 'pocketVisibility', visible: true });
  await worker.clock.advance(1000);
  assert.equal(worker.state().running, false);
  assert.equal(worker.steps(), stoppedAt);
});

test('repeated resize pauses stop computation and late acknowledgements do not resume it', async () => {
  const worker = scheduler();
  worker.start();
  try {
    for (let index = 0; index < 50; index++) {
      worker.send({ type: 'resizePause' });
      const pausedAt = worker.steps(), posted = worker.frames().length;
      await worker.clock.advance(250);
      worker.send({ type: 'framePresented' });
      assert.equal(worker.steps(), pausedAt);
      assert.equal(worker.frames().length, posted);
      assert.equal(worker.state().renderPaused, true);
      assert.equal(worker.state().pendingFrame, null);
      const columns = 32 + index % 5;
      worker.send({ type: 'resizeCommit', columns, lines: 24 });
      await worker.clock.advance(20);
      assert.ok(worker.steps() > pausedAt);
      assert.match(worker.frames().at(-1).frame, new RegExp(`:${columns}x24$`));
      worker.send({ type: 'framePresented' });
    }
  } finally { await worker.stop(); }
});

test('transient motion expires independently while the renderer is paused', async () => {
  const worker = scheduler();
  worker.start();
  try {
    worker.send({ type: 'pocketMotion', motion: { x: 1, y: -1, twist: 1, magnitude: 1 } });
    worker.send({ type: 'resizePause' });
    const pausedAt = worker.steps();
    await worker.clock.advance(800);
    assert.equal(worker.steps(), pausedAt);
    assert.deepEqual(worker.motions, [[1, -1, 1, 1], [0, 0, 0, 0]]);
    assert.equal(worker.messages.filter(message => message.type === 'pocketMotionExpired').length, 1);
    assert.equal(worker.state().pendingFrame, null);
    worker.send({ type: 'resizeCommit', columns: 40, lines: 30 });
    await worker.clock.advance(20);
    assert.ok(worker.steps() > pausedAt);
    assert.match(worker.frames().at(-1).frame, /:40x30$/);
  } finally { await worker.stop(); }
});

test('frame stamps never relabel obsolete pending output after geometry or visibility changes', async () => {
  const worker = scheduler();
  worker.send({type: 'resize', columns: 32, lines: 24});
  worker.send({type: 'pocketVisibility', visible: true, generation: 1});
  worker.start();
  try {
    await worker.clock.advance(40);
    const first = worker.frames()[0];
    assert.deepEqual(first.pocketFrameState, {columns: 32, lines: 24, geometryGeneration: 0, visibilityGeneration: 1});
    assert.notEqual(worker.state().pendingFrame, null);
    // The donor's plain resize does not clear its pending frame; the adapter
    // must do so before a later ACK could label that old frame with new geometry.
    worker.send({type: 'resize', columns: 40, lines: 30, pocketGeometryGeneration: 1});
    assert.equal(worker.state().pendingFrame, null);
    worker.send({type: 'framePresented'});
    assert.equal(worker.frames().length, 1);
    await worker.clock.advance(20);
    assert.match(worker.frames().at(-1).frame, /:40x30$/);
    assert.deepEqual(worker.frames().at(-1).pocketFrameState,
      {columns: 40, lines: 30, geometryGeneration: 1, visibilityGeneration: 1});
    await worker.clock.advance(40);
    assert.notEqual(worker.state().pendingFrame, null);
    worker.send({type: 'pocketVisibility', visible: false, generation: 2});
    const pausedAt = worker.steps();
    worker.send({type: 'framePresented'});
    const posted = worker.frames().length;
    await worker.clock.advance(100);
    assert.equal(worker.frames().length, posted);
    assert.equal(worker.steps(), pausedAt);
    worker.send({type: 'pocketVisibility', visible: true, generation: 3});
    await worker.clock.advance(20);
    assert.equal(worker.frames().length, posted + 1);
    assert.deepEqual(worker.frames().at(-1).pocketFrameState,
      {columns: 40, lines: 30, geometryGeneration: 1, visibilityGeneration: 3});
    assert.deepEqual(first.pocketFrameState, {columns: 32, lines: 24, geometryGeneration: 0, visibilityGeneration: 1});
  } finally { await worker.stop(); }
});
