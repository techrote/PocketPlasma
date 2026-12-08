/* Appended to the staged PlasmaTerm worker. The donor scheduler is retained. */
import {MotionLease, validMotion, validComposition} from './pocket/render-contract.mjs';

const pocketDonorFrameLoop = frameLoop;
frameLoop = function () {
  // Pyodide startup can take seconds. Start the production-rate window with
  // actual frame generation, rather than reporting one frame / cold-start time.
  metricsWindowStarted = performance.now();
  producedFrames = 0;
  computeTotal = 0;
  return pocketDonorFrameLoop();
};

let pocketProducedFramesTotal = 0, pocketMetricsWindowMs = 0;
const pocketDonorOfferFrame = offerFrame;
offerFrame = function (frame) {
  pocketProducedFramesTotal++;
  return pocketDonorOfferFrame(frame);
};
const pocketDonorPostMetrics = postMetrics;
postMetrics = function (now) {
  pocketMetricsWindowMs = now - metricsWindowStarted;
  return pocketDonorPostMetrics(now);
};
const pocketDonorPostMessage = self.postMessage.bind(self);
self.postMessage = function (message, ...options) {
  if (message?.type === 'metrics' && message.metrics) {
    message = {...message, metrics: {...message.metrics,
      metricsWindowMs: pocketMetricsWindowMs,
      metricsWindowFrames: producedFrames,
      producedFramesTotal: pocketProducedFramesTotal,
    }};
  }
  return pocketDonorPostMessage(message, ...options);
};

const pocketMotionLease = new MotionLease(() => {
  if (!runtime) return;
  try {
    runtime.pocket_set_motion(0, 0, 0, 0);
    self.postMessage({type: 'pocketMotionExpired'});
  } catch (error) {
    self.postMessage({type: 'controlError', message: String(error)});
  }
});

self.addEventListener('message', ({data}) => {
  if (!runtime || !data) return;
  if (data.type === 'pocketMotion') {
    const motion = data.motion;
    if (!validMotion(motion)) return;
    try {
      runtime.pocket_set_motion(motion.x, motion.y, motion.twist, motion.magnitude);
      pocketMotionLease.renew();
    } catch (error) {
      self.postMessage({type: 'controlError', message: String(error)});
    }
  } else if (data.type === 'pocketComposition') {
    if (!validComposition(data.mode, data.intensity, data.scale)) return;
    try {
      runtime.pocket_set_composition(data.mode, data.intensity, data.scale);
    } catch (error) {
      self.postMessage({type: 'controlError', message: String(error)});
    }
  } else if (data.type === 'pocketCommand' && ['I', 'K', 'P'].includes(data.key)) {
    try {
      runtime.pocket_command(data.key);
      flushRuntimeState();
    } catch (error) {
      self.postMessage({type: 'controlError', message: String(error)});
    }
  }
});
