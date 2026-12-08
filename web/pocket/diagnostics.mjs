export const COUNTERS = Object.freeze([
  'receivedFrames', 'presentedFrames', 'droppedFrames', 'coalescedFrames',
  'imuSamples', 'validRecords', 'invalidRecords', 'staleRecords', 'ledSent', 'ledReplaced',
]);

const counter = value => Number.isSafeInteger(value) && value >= 0 ? value : null;
export const measuredNumber = value => Number.isFinite(value) && value >= 0 ? value : null;
const canonicalCounters = values => Object.fromEntries(COUNTERS.map(key => [key, counter(values?.[key])]));

// Display/input rates use actual cumulative counter differences over an explicit
// browser-time window. Missing observations stay missing, and a new source,
// counter reset or long inactive gap cannot manufacture a rate spike.
export class MeasurementWindow {
  constructor({windowMs = 2000, minimumMs = 500, maximumGapMs = 5000} = {}) {
    if (![windowMs, minimumMs, maximumGapMs].every(value => Number.isFinite(value) && value > 0)
        || minimumMs > windowMs || maximumGapMs < windowMs) throw new RangeError('Invalid measurement window');
    this.windowMs = windowMs; this.minimumMs = minimumMs; this.maximumGapMs = maximumGapMs;
    this.reset();
  }

  reset() { this.history = []; this.last = null; this.identity = null; this.latest = null; }

  update(values, now, identity = '') {
    if (!Number.isFinite(now) || now < 0) throw new RangeError('Invalid measurement clock');
    const counts = canonicalCounters(values);
    if (this.last && now < this.last.now) throw new RangeError('Measurement time must increase');
    const rolledBack = this.last && COUNTERS.some(key => counts[key] !== null && this.last.counts[key] !== null && counts[key] < this.last.counts[key]);
    if (this.identity !== identity || rolledBack || (this.last && now - this.last.now > this.maximumGapMs)) this.reset();
    this.identity = identity; this.last = {now, counts};
    if (!this.history.length || now - this.history.at(-1).now >= 100) this.history.push(this.last);
    // Retain one boundary sample just before the target interval and no more
    // than 32 observations even if a caller supplies a very long window.
    while (this.history.length > 2 && this.history[1].now <= now - this.windowMs) this.history.shift();
    while (this.history.length > 32) this.history.shift();
    const first = this.history[0], durationMs = now - first.now;
    const rates = Object.fromEntries(COUNTERS.map(key => [key,
      durationMs >= this.minimumMs && counts[key] !== null && first.counts[key] !== null
        ? (counts[key] - first.counts[key]) * 1000 / durationMs : null,
    ]));
    this.latest = {durationMs, ready: durationMs >= this.minimumMs, counts, rates};
    return this.latest;
  }
}

export function workerMeasurement(worker) {
  const frames = counter(worker?.metricsWindowFrames), durationMs = measuredNumber(worker?.metricsWindowMs);
  return {
    frames, durationMs, producedFramesTotal: counter(worker?.producedFramesTotal),
    producedFps: frames !== null && durationMs !== null && durationMs > 0
      ? frames * 1000 / durationMs : measuredNumber(worker?.producedFps),
    averageComputeMs: measuredNumber(worker?.averageComputeMs),
    configuredFps: measuredNumber(worker?.fps),
  };
}

// Import failures can happen before the runtime bridge exists. The pinned
// donor reports those through #status; worker failures use the typed lifecycle
// once the bridge is present. Rejected controls are not renderer failures.
export function rendererStatus({ready = false, lifecycle, fatalError, donorError = ''} = {}) {
  const bounded = value => typeof value === 'string' ? value.trim().slice(0, 360) : '';
  const failure = bounded(lifecycle?.error) || bounded(fatalError);
  if (lifecycle?.state === 'failed' || failure) {
    return {state: 'failed', error: failure || 'The renderer worker stopped unexpectedly.'};
  }
  if (lifecycle?.state === 'ready') return {state: 'ready', error: null};
  const message = bounded(donorError);
  if (/^PlasmaTerm (?:could not (?:start|load its terminal):|needs HTTP\.)/.test(message)) {
    return {state: 'failed', error: message};
  }
  return {state: ready ? 'ready' : 'starting', error: null};
}

export function parseProvenance(text) {
  if (typeof text !== 'string' || text.length > 128 * 1024) throw new RangeError('Source manifest is too large');
  const value = JSON.parse(text);
  if (value?.schema !== 'pocketplasma-stage-v1') throw new RangeError('Unknown source manifest');
  const sha = field => typeof field === 'string' && /^[a-f0-9]{40}$/i.test(field) ? field.toLowerCase() : null;
  return {
    available: true, kind: 'staging manifest', integrationSha: sha(value.integration_sha),
    integrationTree: sha(value.integration_tree),
    integrationDirty: typeof value.integration_dirty === 'boolean' ? value.integration_dirty : null,
    upstreamSha: sha(value.sha), localAssets: value.local_assets === true,
    upstreamRepository: typeof value.source === 'string' ? value.source.slice(0, 100) : null,
    license: typeof value.license === 'string' ? value.license.slice(0, 40) : null,
  };
}
