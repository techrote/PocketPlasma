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
let pocketRenderVisible = true, pocketResizePaused = false;
let pocketFrameState = {columns: 0, lines: 0, geometryGeneration: 0, visibilityGeneration: 0};

function pocketApplyPauseState() {
  // The donor's resize handler runs first. Reapply both independent reasons so
  // a commit in a hidden page, or visibility recovery during a drag, cannot
  // accidentally resume computation. The frame loop itself is unchanged.
  renderPaused = !pocketRenderVisible || pocketResizePaused;
  if (renderPaused) pendingFrame = null;
  self.postMessage({type: 'pocketRenderState', visible: pocketRenderVisible,
    resizePaused: pocketResizePaused, paused: renderPaused,
    producedFramesAtChange: pocketProducedFramesTotal});
}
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
  if (message?.type === 'frame') {
    message = {...message, pocketFrameState: {...pocketFrameState}};
  } else if (message?.type === 'metrics' && message.metrics) {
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
  if (!data) return;
  if ((data.type === 'start' && !running) || (runtime && ['resize', 'resizeCommit'].includes(data.type))) {
    // The donor has applied this geometry before this listener runs (startup
    // itself awaits Python). Never label an older pending frame with a new size.
    pendingFrame = null;
    pocketFrameState = {...pocketFrameState, columns: data.columns, lines: data.lines,
      geometryGeneration: Number.isSafeInteger(data.pocketGeometryGeneration) && data.pocketGeometryGeneration >= 0
        ? data.pocketGeometryGeneration : pocketFrameState.geometryGeneration};
  }
  if (data.type === 'pocketVisibility') {
    if (typeof data.visible !== 'boolean' || data.generation !== undefined
        && (!Number.isSafeInteger(data.generation) || data.generation < 0)) return;
    if (data.generation !== undefined && data.generation !== pocketFrameState.visibilityGeneration) {
      pendingFrame = null;
      pocketFrameState = {...pocketFrameState, visibilityGeneration: data.generation};
    }
    const previouslyVisible = pocketRenderVisible;
    pocketRenderVisible = data.visible;
    pocketApplyPauseState();
    if (!pocketRenderVisible && previouslyVisible && runtime) {
      try { runtime.pocket_set_motion(0, 0, 0, 0); }
      catch (error) { self.postMessage({type: 'controlError', message: String(error)}); }
    }
  } else if (data.type === 'resizePause' || data.type === 'resizeCommit') {
    pocketResizePaused = data.type === 'resizePause';
    pocketApplyPauseState();
  }
  if (!runtime) return;
  if (data.type === 'pocketMotion') {
    const motion = data.motion;
    if (!pocketRenderVisible || !validMotion(motion)) return;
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
