import test from 'node:test';
import assert from 'node:assert/strict';
import { createGraphicsController } from '../../web/pocket/experimental-webgl/graphics.mjs';

function fixture({ broken = false } = {}) {
  let lost = null;
  const calls = { loaded: 0, disposed: 0, refreshed: 0 };
  class WebglAddon {
    onContextLoss(handler) { lost = handler; return { dispose() { lost = null; } }; }
    dispose() { calls.disposed += 1; }
  }
  const terminal = { rows: 24, loadAddon() {
    calls.loaded += 1;
    if (broken) throw new Error('WebGL2 is unavailable');
  }, refresh() { calls.refreshed += 1; } };
  return { terminal, WebglAddon, calls, lose() { lost?.(); } };
}

test('graphics stays DOM until explicitly selected, and public disposal restores it', async () => {
  const f = fixture();
  const graphics = createGraphicsController(f.terminal, { load: async () => f });
  assert.equal(graphics.status().active, 'dom');
  assert.equal(f.calls.loaded, 0);
  assert.equal((await graphics.select('webgl')).active, 'webgl');
  await graphics.select('webgl');
  assert.equal(f.calls.loaded, 1);
  assert.equal((await graphics.select('dom')).active, 'dom');
  assert.equal(f.calls.disposed, 1);
});

test('a pending import cannot re-enable WebGL after DOM was requested', async () => {
  const f = fixture();
  let release;
  const graphics = createGraphicsController(f.terminal, { load: () => new Promise(resolve => { release = resolve; }) });
  const loading = graphics.select('webgl');
  await Promise.resolve();
  await graphics.select('dom');
  release(f);
  await loading;
  assert.equal(graphics.status().active, 'dom');
  assert.equal(f.calls.loaded, 0);
});

test('context loss falls back once and requires explicit retry', async () => {
  const f = fixture();
  const graphics = createGraphicsController(f.terminal, { load: async () => f });
  await graphics.select('webgl');
  f.lose(); f.lose();
  const status = graphics.status();
  assert.equal(status.requested, 'webgl');
  assert.equal(status.active, 'dom');
  assert.equal(status.contextLosses, 1);
  assert.equal(status.fallbacks, 1);
  assert.equal(f.calls.disposed, 1);
  assert.equal((await graphics.select('webgl')).active, 'webgl');
});

test('missing module and unsupported context retain usable DOM fallback', async () => {
  for (const broken of [false, true]) {
    const f = fixture({ broken });
    const graphics = createGraphicsController(f.terminal, { load: async () => {
      if (!broken) throw new Error('Module missing');
      return f;
    } });
    const status = await graphics.select('webgl');
    assert.equal(status.active, 'dom');
    assert.equal(status.pending, false);
    assert.equal(status.fallbacks, 1);
    assert.match(status.lastError, broken ? /WebGL2/ : /Module missing/);
    assert.equal(f.calls.disposed, broken ? 1 : 0);
  }
});
