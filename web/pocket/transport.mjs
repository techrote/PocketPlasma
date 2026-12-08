import {TelemetryDecoder, encodeLedFrame, LED_FRAME_BYTES} from './protocol.mjs';

const errorMessage = error => error?.message || String(error);
const ignore = promise => Promise.resolve(promise).catch(() => {});

// A lost device must not keep an application task waiting forever. Rejection
// handlers remain attached even when the underlying browser operation is late.
async function deadline(promise, milliseconds, message) {
  let timer;
  try {
    return await Promise.race([
      promise,
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error(message)), milliseconds);
      }),
    ]);
  } finally {
    clearTimeout(timer);
  }
}

class Transport {
  constructor(onFrame, onStatus, options = {}) {
    this.onFrame = onFrame;
    this.onStatus = onStatus;
    this.onState = options.onState || (() => {});
    this.decoder = new TelemetryDecoder();
    this.closed = false;
    this.state = 'idle';
    this.sent = 0;
    this.replaced = 0;
    this.received = 0;
    this.lastError = '';
  }

  transition(state, reason) {
    this.state = state;
    this.onStatus(reason);
    this.onState({state, reason});
  }

  receive(bytes) {
    if (this.closed) return;
    for (const item of this.decoder.push(bytes)) {
      // A callback is allowed to switch source while processing this batch.
      if (this.closed) break;
      this.received++;
      this.onFrame(item);
    }
  }

  get stats() {
    return {state: this.state, received: this.received, sent: this.sent,
      replaced: this.replaced, invalid: this.decoder.invalid,
      stale: this.decoder.stale, lastError: this.lastError};
  }
}

// requestPort is called during the explicit Connect USB gesture, before the
// first await. Full Chromium support does not establish CEF chooser support.
export class WebSerialTransport extends Transport {
  constructor(onFrame, onStatus, options = {}) {
    super(onFrame, onStatus, options);
    this.serial = options.serial || globalThis.navigator?.serial;
    this.writeTimeout = options.writeTimeout ?? 500;
    this.closeTimeout = options.closeTimeout ?? 500;
    this.latest = null;
    this.busy = false;
    this.port = null;
    this.reader = null;
    this.writer = null;
    this.opened = false;
    this.closing = null;
  }

  static supported() {
    return globalThis.isSecureContext !== false &&
      typeof globalThis.navigator?.serial?.requestPort === 'function';
  }

  async connect() {
    if (this.closed || this.state !== 'idle') throw new Error('Connection already used');
    if (!this.serial?.requestPort || globalThis.isSecureContext === false) {
      throw new Error('WebSerial requires a supported browser and a secure context');
    }
    this.transition('selecting', 'Choose the PocketPlasma USB CDC device');
    // Do not put an await or a timer before this call: preserve user activation.
    try {
      const selection = this.serial.requestPort();
      const port = await selection;
      if (this.closed) throw new Error('Connection superseded');
      this.port = port;
      this.transition('opening', 'Opening USB CDC');
      await port.open({baudRate: 115200, bufferSize: 4096});
      this.opened = true;
      if (this.closed) {
        await this.closePort();
        throw new Error('Connection superseded');
      }
      // TinyUSB treats CDC as connected when the host asserts DTR. The Web
      // Serial open() contract leaves modem-signal defaults to the OS; request
      // this level explicitly without toggling reset/RTS or sending a command.
      await deadline(port.setSignals({dataTerminalReady: true}),
        this.writeTimeout, 'USB CDC readiness signal timed out');
      if (this.closed) {
        await this.closePort();
        throw new Error('Connection superseded');
      }
      if (!port.readable || !port.writable) throw new Error('USB CDC streams unavailable');
      this.reader = port.readable.getReader();
      this.writer = port.writable.getWriter();
      this.decoder.reset();
      this.onDisconnect = event => {
        if (event.port === port || event.target === port) void this.disconnect('USB device unplugged');
      };
      this.serial.addEventListener?.('disconnect', this.onDisconnect);
      this.transition('connected', 'USB CDC connected · waiting for IMU');
      this.readTask = this.readLoop(this.reader);
    } catch (error) {
      if (!this.closed) {
        this.lastError = errorMessage(error);
        await this.disconnect('USB: ' + this.lastError);
      }
      throw error;
    }
  }

  async readLoop(reader) {
    let reason = 'USB CDC stream ended';
    try {
      while (!this.closed) {
        const {done, value} = await reader.read();
        if (done || this.closed) break;
        this.receive(value);
      }
    } catch (error) {
      this.lastError = errorMessage(error);
      reason = 'Serial read lost: ' + this.lastError;
    } finally {
      try { reader.releaseLock(); } catch {}
      if (this.reader === reader) this.reader = null;
      if (!this.closed) void this.disconnect(reason);
    }
  }

  sendLed(rgb, seq) {
    if (this.closed || this.state !== 'connected' || !this.writer) return false;
    const packet = encodeLedFrame(rgb, seq);
    if (this.latest) this.replaced++;
    this.latest = packet;
    if (!this.busy) this.writeTask = this.flush(this.writer);
    return true;
  }

  clearPending() {
    if (this.latest) this.replaced++;
    this.latest = null;
  }

  async flush(writer) {
    this.busy = true;
    try {
      while (!this.closed && this.latest) {
        const next = this.latest;
        this.latest = null;
        await deadline(writer.write(next), this.writeTimeout, 'Serial write timed out');
        if (!this.closed) this.sent++;
      }
    } catch (error) {
      if (!this.closed) {
        this.lastError = errorMessage(error);
        void this.disconnect('Serial write lost: ' + this.lastError);
      }
    } finally {
      this.busy = false;
    }
  }

  async closePort() {
    const port = this.port;
    if (!port || !this.opened) return;
    this.opened = false;
    this.port = null;
    await ignore(deadline(port.close(), this.closeTimeout, 'Serial close timed out'));
  }

  disconnect(reason = 'USB CDC disconnected') {
    if (this.closing) return this.closing;
    this.closed = true;
    this.clearPending();
    this.serial?.removeEventListener?.('disconnect', this.onDisconnect);
    this.transition('disconnected', reason);
    // Capture each lock before asynchronous cleanup: a late read/write cannot
    // accidentally release a newer connection's streams.
    const reader = this.reader, writer = this.writer;
    this.reader = null;
    this.writer = null;
    this.closing = (async () => {
      const attempts = [];
      if (reader) attempts.push(ignore(deadline(reader.cancel(), this.closeTimeout, 'Serial cancel timed out')));
      if (writer) attempts.push(ignore(deadline(writer.abort(), this.closeTimeout, 'Serial abort timed out')));
      await Promise.all(attempts);
      try { reader?.releaseLock(); } catch {}
      try { writer?.releaseLock(); } catch {}
      await this.closePort();
      // If port.open is still pending, connect() closes it when it settles.
    })();
    return this.closing;
  }
}

export class LocalBridgeTransport extends Transport {
  constructor(onFrame, onStatus, options = {}) {
    super(onFrame, onStatus, options);
    this.WebSocket = options.WebSocket || globalThis.WebSocket;
    this.connectTimeout = options.connectTimeout ?? 5000;
    this.ws = null;
  }

  connect() {
    if (this.closed || this.state !== 'idle') return Promise.reject(new Error('Connection already used'));
    if (!this.WebSocket) return Promise.reject(new Error('WebSocket is unavailable'));
    this.transition('connecting', 'Connecting to local bridge');
    const ws = new this.WebSocket('ws://127.0.0.1:8765');
    this.ws = ws;
    ws.binaryType = 'arraybuffer';
    const current = () => !this.closed && this.ws === ws;
    return new Promise((resolve, reject) => {
      let settled = false;
      const settle = error => {
        if (settled) return;
        settled = true;
        clearTimeout(this.timer);
        this.rejectConnect = null;
        if (error) reject(error); else resolve();
      };
      this.rejectConnect = reason => settle(new Error(reason));
      this.timer = setTimeout(() => {
        if (current()) void this.disconnect('Local bridge connection timed out');
      }, this.connectTimeout);
      ws.onopen = () => {
        if (!current()) { ws.close(); return; }
        this.decoder.reset();
        this.transition('connected', 'Local bridge connected · waiting for IMU');
        settle();
      };
      ws.onmessage = event => {
        if (!current()) return;
        if (typeof event.data === 'string') {
          if (event.data.length > 8192) { this.decoder.invalid++; return; }
          this.receive(new TextEncoder().encode(event.data));
        } else if (event.data instanceof ArrayBuffer) {
          this.receive(new Uint8Array(event.data));
        } else {
          this.decoder.invalid++;
        }
      };
      ws.onerror = () => {
        if (current()) void this.disconnect('Local bridge unavailable; start the bridge with an explicit port');
      };
      ws.onclose = event => {
        if (!current()) return;
        const reason = event.code === 1013 ? 'Local bridge is in use by another client'
          : event.code === 1011 ? 'Local bridge lost the CDC port; check its terminal, then reconnect'
          : event.code === 1008 ? 'Local bridge rejected an invalid LED packet; reconnect after checking the build'
          : 'Local bridge disconnected';
        void this.disconnect(reason);
      };
    });
  }

  sendLed(rgb, seq) {
    const ws = this.ws;
    if (this.closed || this.state !== 'connected' || ws?.readyState !== 1) return false;
    // Browser WebSocket cannot replace queued bytes. Keep its queue to at most
    // two packets including the next send, and drop superseded output instead.
    if (ws.bufferedAmount > LED_FRAME_BYTES) { this.replaced++; return false; }
    try {
      ws.send(encodeLedFrame(rgb, seq));
      this.sent++;
      return true;
    } catch (error) {
      this.lastError = errorMessage(error);
      void this.disconnect('Bridge write lost: ' + this.lastError);
      return false;
    }
  }

  clearPending() {} // Queued WebSocket bytes cannot be revoked; device watchdog is authoritative.

  async disconnect(reason = 'Local bridge disconnected') {
    if (this.closed) return;
    this.closed = true;
    clearTimeout(this.timer);
    this.rejectConnect?.(reason);
    const ws = this.ws;
    this.ws = null;
    if (ws) {
      ws.onmessage = null;
      ws.onopen = null;
      ws.onclose = null;
      ws.onerror = null;
      try { ws.close(); } catch {}
    }
    this.transition('disconnected', reason);
  }
}
