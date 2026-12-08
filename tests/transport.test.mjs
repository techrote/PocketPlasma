import assert from 'node:assert/strict';
import test from 'node:test';
import {WebSerialTransport, LocalBridgeTransport} from '../web/pocket/transport.mjs';
import {decodeLedFrame} from '../web/pocket/protocol.mjs';

const tick = () => new Promise(resolve => setImmediate(resolve));
const deferred = () => {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return {promise, resolve, reject};
};
const telemetry = seq => new TextEncoder().encode(JSON.stringify({v:1,type:'imu',seq,ms:seq,
  pitch:0,roll:0,yawRate:0,touch:0,boot:false,shake:false}) + '\n');
const rgb = new Uint8Array(192).fill(255);

function serialFixture({opening, signals, write} = {}) {
  const stats = {opened:0,closed:0,cancelled:0,aborted:0,writes:[],signals:[]};
  let controller;
  const port = {
    readable: new ReadableStream({
      start(value) { controller = value; },
      cancel() { stats.cancelled++; },
    }),
    writable: new WritableStream({
      write(value) { stats.writes.push(value.slice()); return write?.(value); },
      abort() { stats.aborted++; },
    }),
    async open() { stats.opened++; await opening; },
    async setSignals(value) { stats.signals.push(value); await signals; },
    async close() {
      assert.equal(this.readable.locked, false, 'read lock released before port.close');
      assert.equal(this.writable.locked, false, 'write lock released before port.close');
      stats.closed++;
    },
  };
  const serial = new EventTarget();
  serial.requestPort = () => Promise.resolve(port);
  return {port, serial, stats, input: () => controller};
}

function transport(fixture, onFrame = () => {}, options = {}) {
  const states = [];
  const value = new WebSerialTransport(onFrame, () => {}, {
    serial: fixture.serial, onState: event => states.push(event.state), ...options,
  });
  return {value, states};
}

test('USB chooser is invoked in the gesture and a late selection cannot open after disconnect', async () => {
  const fixture = serialFixture(), selected = deferred();
  let choosing = false;
  fixture.serial.requestPort = () => { choosing = true; return selected.promise; };
  const {value} = transport(fixture);
  const connecting = value.connect();
  assert.equal(choosing, true);
  await value.disconnect();
  selected.resolve(fixture.port);
  await assert.rejects(connecting, /superseded/);
  assert.equal(fixture.stats.opened, 0);
  assert.equal(value.state, 'disconnected');
});

test('USB opening that completes after cancellation is closed exactly once', async () => {
  const opening = deferred(), fixture = serialFixture({opening: opening.promise});
  const {value} = transport(fixture);
  const connecting = value.connect();
  await tick();
  assert.equal(fixture.stats.opened, 1);
  await value.disconnect();
  opening.resolve();
  await assert.rejects(connecting, /superseded/);
  await value.disconnect();
  assert.equal(fixture.stats.closed, 1);
  assert.equal(value.port, null);
  assert.deepEqual(fixture.stats.signals, []);
});

test('USB explicitly asserts DTR before acquiring streams and fences late readiness', async () => {
  const ready = deferred(), fixture = serialFixture({signals: ready.promise});
  const {value} = transport(fixture);
  const connecting = value.connect();
  await tick();
  assert.deepEqual(fixture.stats.signals, [{dataTerminalReady:true}]);
  assert.equal(value.state, 'opening');
  assert.equal(value.sendLed(rgb, 0), false);
  assert.equal(fixture.port.readable.locked, false);
  await value.disconnect();
  ready.resolve();
  await assert.rejects(connecting, /superseded/);
  assert.equal(fixture.stats.closed, 1);
  assert.equal(value.state, 'disconnected');
});

test('USB readiness failure or timeout closes the selected port without starting IO', async () => {
  for (const fails of [true,false]) {
    const ready = deferred(), fixture = serialFixture({signals: ready.promise});
    const {value} = transport(fixture, () => {}, {writeTimeout:10});
    const connecting = value.connect();
    const rejected = assert.rejects(connecting, fails ? /signals denied/ : /signal timed out/);
    if (fails) ready.reject(new Error('signals denied'));
    await rejected;
    assert.equal(value.state, 'disconnected');
    assert.equal(fixture.stats.closed, 1);
    assert.equal(fixture.port.readable.locked, false);
    assert.equal(fixture.stats.writes.length, 0);
    ready.resolve();
  }
});

test('USB writes keep one in-flight packet and only the newest unsent packet', async () => {
  const first = deferred();
  const fixture = serialFixture({write: () => fixture.stats.writes.length === 1 ? first.promise : undefined});
  const {value} = transport(fixture);
  await value.connect();
  value.sendLed(rgb, 0);
  for (let seq = 1; seq <= 100; seq++) value.sendLed(rgb, seq);
  await tick();
  assert.equal(fixture.stats.writes.length, 1);
  assert.equal(value.stats.replaced, 99);
  first.resolve();
  await value.writeTask;
  assert.deepEqual(fixture.stats.writes.map(packet => decodeLedFrame(packet).seq), [0,100]);
  assert.equal(value.stats.sent, 2);
  await value.disconnect();
  assert.equal(fixture.stats.closed, 1);
});

test('clearPending revokes unsent USB output, including on a stale-input interruption', async () => {
  const first = deferred(), fixture = serialFixture({write: () => first.promise});
  const {value} = transport(fixture);
  await value.connect();
  value.sendLed(rgb, 1);
  value.sendLed(rgb, 2);
  value.clearPending();
  first.resolve();
  await value.writeTask;
  assert.equal(fixture.stats.writes.length, 1);
  await value.disconnect();
});

test('USB write failure and end-of-input release both stream locks', async () => {
  for (const failedWrite of [true,false]) {
    const fixture = serialFixture({write: () => failedWrite ? Promise.reject(new Error('unplugged')) : undefined});
    const {value, states} = transport(fixture);
    await value.connect();
    if (failedWrite) value.sendLed(rgb, 1); else fixture.input().close();
    await tick();
    await value.closing;
    assert.equal(value.state, 'disconnected');
    assert.equal(fixture.stats.closed, 1);
    assert.equal(fixture.port.readable.locked, false);
    assert.equal(fixture.port.writable.locked, false);
    assert.equal(states.filter(state => state === 'disconnected').length, 1);
  }
});

test('a stalled USB sink times out without blocking disconnect or retaining locks', async () => {
  const stalled = deferred(), fixture = serialFixture({write: () => stalled.promise});
  const {value} = transport(fixture, () => {}, {writeTimeout:10,closeTimeout:10});
  await value.connect();
  value.sendLed(rgb, 1);
  value.sendLed(rgb, 2);
  await value.writeTask;
  await value.closing;
  assert.equal(value.state, 'disconnected');
  assert.match(value.stats.lastError, /timed out/);
  assert.equal(fixture.port.readable.locked, false);
  assert.equal(fixture.port.writable.locked, false);
  assert.equal(fixture.stats.writes.length, 1);
  stalled.resolve();
  await tick();
});

test('switching source in a telemetry callback fences the rest of the old batch', async () => {
  const fixture = serialFixture(), seen = [];
  const {value} = transport(fixture, frame => { seen.push(frame.seq); void value.disconnect(); });
  await value.connect();
  const a = telemetry(1), b = telemetry(2), batch = new Uint8Array(a.length+b.length);
  batch.set(a);batch.set(b,a.length);
  fixture.input().enqueue(batch);
  await tick();
  await value.closing;
  assert.deepEqual(seen, [1]);
});

class Socket {
  static instances = [];
  constructor(url) { this.url=url;this.readyState=0;this.bufferedAmount=0;this.writes=[];Socket.instances.push(this); }
  open() { this.readyState=1;this.onopen?.(); }
  send(value) { this.writes.push(value); }
  close() { this.readyState=3;this.closed=true; }
}
function bridge(onFrame = () => {}, options = {}) {
  return new LocalBridgeTransport(onFrame, () => {}, {WebSocket:Socket, ...options});
}

test('bridge connection resolves only on open and bounds the browser output buffer', async () => {
  const value = bridge(), connected = value.connect(), socket = Socket.instances.at(-1);
  assert.equal(value.state, 'connecting');
  assert.equal(value.sendLed(rgb, 1), false);
  socket.open();await connected;
  assert.equal(socket.url, 'ws://127.0.0.1:8765');
  assert.equal(value.sendLed(rgb, 2), true);
  socket.bufferedAmount=203;
  assert.equal(value.sendLed(rgb, 3), false);
  assert.equal(value.stats.replaced, 1);
  assert.equal(socket.writes.length, 1);
  await value.disconnect();
});

test('bridge cancellation, busy-device failure, and timeout reject the pending handshake', async () => {
  for (const cause of ['cancel','busy','timeout']) {
    const value = bridge(() => {}, {connectTimeout:10});
    const connected = value.connect(), socket = Socket.instances.at(-1);
    const rejected = assert.rejects(connected, cause === 'busy' ? /another client/ : /disconnected|timed out/);
    if (cause === 'cancel') await value.disconnect();
    if (cause === 'busy') socket.onclose({code:1013});
    await rejected;
    assert.equal(value.state, 'disconnected');
    assert.equal(socket.onmessage, null);
    assert.equal(socket.closed, true);
  }
});

test('late bridge callbacks cannot revive or deliver into a disconnected source', async () => {
  const seen = [], value = bridge(frame => seen.push(frame));
  const connected = value.connect(), socket = Socket.instances.at(-1);
  socket.open();await connected;
  const late = socket.onmessage;
  await value.disconnect();
  late({data:telemetry(1).buffer});
  assert.deepEqual(seen, []);
  assert.equal(value.sendLed(rgb, 2), false);
});
