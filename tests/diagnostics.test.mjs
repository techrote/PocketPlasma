import test from 'node:test';
import assert from 'node:assert/strict';
import {MeasurementWindow, workerMeasurement, rendererStatus, parseProvenance} from '../web/pocket/diagnostics.mjs';

test('display rates are counter deltas over the actual measured interval', () => {
  const measurement = new MeasurementWindow();
  assert.equal(measurement.update({presentedFrames: 1000}, 10000).rates.presentedFrames, null);
  assert.equal(measurement.update({presentedFrames: 1030}, 10500).rates.presentedFrames, 60);
  assert.equal(measurement.update({presentedFrames: 1060}, 11000).rates.presentedFrames, 60);
  const result = measurement.update({presentedFrames: 1090}, 12000);
  assert.equal(result.durationMs, 2000);
  assert.equal(result.rates.presentedFrames, 45);
  assert.equal(result.rates.imuSamples, null);
  assert.equal(result.counts.presentedFrames, 1090);
});

test('inactive gaps, source changes and counter resets start a new observation window', () => {
  const measurement = new MeasurementWindow();
  measurement.update({presentedFrames: 10, imuSamples: 20}, 0, 'usb-1');
  measurement.update({presentedFrames: 70, imuSamples: 50}, 1000, 'usb-1');
  assert.equal(measurement.update({presentedFrames: 10000, imuSamples: 90}, 15000, 'usb-1').ready, false);
  assert.equal(measurement.update({presentedFrames: 10060, imuSamples: 120}, 16000, 'usb-1').rates.imuSamples, 30);
  assert.equal(measurement.update({presentedFrames: 10120, imuSamples: 3}, 17000, 'usb-2').rates.imuSamples, null);
  assert.equal(measurement.update({presentedFrames: 0, imuSamples: 5}, 18000, 'usb-2').ready, false);
  assert.throws(() => measurement.update({}, 17999, 'usb-2'));
});

test('stalled counters report zero and absent or invalid observations stay unknown', () => {
  const measurement = new MeasurementWindow();
  measurement.update({presentedFrames: 10, ledSent: 20, invalidRecords: NaN}, 0);
  const result = measurement.update({presentedFrames: 10, ledSent: 20, invalidRecords: -1, staleRecords: Infinity}, 1000);
  assert.equal(result.rates.presentedFrames, 0);
  assert.equal(result.rates.ledSent, 0);
  assert.equal(result.counts.invalidRecords, null);
  assert.equal(result.rates.invalidRecords, null);
  assert.equal(result.counts.staleRecords, null);
});

test('long diagnostics sessions retain bounded history without rate drift', () => {
  const measurement = new MeasurementWindow();
  let result;
  for (let time = 0; time <= 600000; time += 10) {
    result = measurement.update({presentedFrames: time / 10}, time);
    assert.ok(measurement.history.length <= 32);
  }
  assert.equal(result.durationMs, 2000);
  assert.equal(result.rates.presentedFrames, 100);
});

test('worker generation rate uses the worker interval instead of bucket arrival timing', () => {
  const measured = workerMeasurement({metricsWindowFrames: 120, metricsWindowMs: 2000, producedFramesTotal: 9999, producedFps: 5, averageComputeMs: 3.25, fps: 60});
  assert.equal(measured.producedFps, 60);
  assert.equal(measured.durationMs, 2000);
  assert.equal(measured.producedFramesTotal, 9999);
  assert.equal(measured.averageComputeMs, 3.25);
  assert.equal(workerMeasurement({}).producedFps, null);
  assert.equal(workerMeasurement({metricsWindowFrames: 0, metricsWindowMs: 1000}).producedFps, 0);
});

test('renderer failure status distinguishes terminal imports, fatal workers and rejected controls', () => {
  assert.deepEqual(rendererStatus(), {state: 'starting', error: null});
  assert.equal(rendererStatus({donorError: 'PlasmaTerm could not load its terminal: 404'}).state, 'failed');
  assert.equal(rendererStatus({donorError: 'PlasmaTerm could not start: Python failed'}).state, 'failed');
  assert.equal(rendererStatus({ready: true, donorError: 'Control was rejected: invalid gain'}).state, 'ready');
  assert.equal(rendererStatus({lifecycle: {state: 'failed', error: 'Worker failed'}}).error, 'Worker failed');
  assert.equal(rendererStatus({ready: true, fatalError: 'lost worker'}).state, 'failed');
  assert.equal(rendererStatus({fatalError: 'x'.repeat(10000)}).error.length, 360);
  // A fresh ready message can arrive before the donor hides the old overlay.
  assert.equal(rendererStatus({lifecycle: {state: 'ready', error: null}, donorError: 'PlasmaTerm could not start: old error'}).state, 'ready');
});

test('diagnostic provenance is bounded and never substitutes an upstream SHA for integration identity', () => {
  const upstream = 'a'.repeat(40), integration = 'b'.repeat(40);
  const value = {schema: 'pocketplasma-stage-v1', sha: upstream, source: 'techrote/PlasmaTerm', local_assets: true, license: 'AGPL-3.0'};
  assert.equal(parseProvenance(JSON.stringify(value)).integrationSha, null);
  assert.equal(parseProvenance(JSON.stringify({...value, integration_sha: integration})).integrationSha, integration);
  assert.equal(parseProvenance(JSON.stringify({...value, integration_sha: '../not-a-commit'})).integrationSha, null);
  const dirty = parseProvenance(JSON.stringify({...value, integration_sha: integration,
    integration_tree: 'C'.repeat(40), integration_dirty: true}));
  assert.equal(dirty.integrationSha, integration);
  assert.equal(dirty.integrationTree, 'c'.repeat(40));
  assert.equal(dirty.integrationDirty, true);
  assert.equal(parseProvenance(JSON.stringify({...value, integration_dirty: false})).integrationDirty, false);
  assert.equal(parseProvenance(JSON.stringify(value)).integrationDirty, null);
  assert.equal(parseProvenance(JSON.stringify({...value, integration_tree: 'local files', integration_dirty: 'false'})).integrationTree, null);
  assert.equal(parseProvenance(JSON.stringify({...value, integration_dirty: 'false'})).integrationDirty, null);
  assert.throws(() => parseProvenance(JSON.stringify({...value, schema: 'other'})));
  assert.throws(() => parseProvenance(' '.repeat(128 * 1024 + 1)));
});
