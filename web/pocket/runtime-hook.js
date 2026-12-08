/* Appended to the staged PlasmaTerm browser module. */
import './pocket/stage-keyboard.mjs';
import {validMotion, validComposition, MOTION_TTL_MS} from './pocket/render-contract.mjs';
import {sampleTerminalGrid} from './pocket/terminal-sampling.mjs';

(() => {
  // This viewport is an animated instrument, not a terminal prompt. Hiding the
  // text cursor leaves keyboard input intact and removes a white cell overlay.
  terminal.write('\x1b[?25l');
  let ledCache = null, sampledFrame = -1, sampledAt = 0, samplingErrors = 0, invalidatedAtFrame = -1;
  let capturePending = null, expiredMotionCount = 0, controlErrors = 0, lastControlError = null;
  let fatalError = null;
  let pageActive = true, visibilitySent = null, visibilityGeneration = 0, scheduling = null;
  let geometryGeneration = 0;
  const donorWorkerPostMessage = worker.postMessage.bind(worker);
  worker.postMessage = function (data, ...options) {
    if (data?.type === 'resize' || data?.type === 'resizeCommit') {
      data = {...data, pocketGeometryGeneration: geometryGeneration};
    }
    return donorWorkerPostMessage(data, ...options);
  };

  const inStudio = element => Boolean(element?.closest?.('#pocket-controller'));
  const donorEditingControlActive = editingControlActive;
  editingControlActive = target => donorEditingControlActive(target)
    || inStudio(target) || inStudio(document.activeElement);
  const donorSetKeyboardOwnership = setKeyboardOwnership;
  setKeyboardOwnership = owned => donorSetKeyboardOwnership(Boolean(owned) && !inStudio(document.activeElement));
  document.addEventListener('focusin', event => {
    if (inStudio(event.target)) setKeyboardOwnership(false);
  });
  document.addEventListener('pointerdown', event => {
    if (inStudio(event.target)) setKeyboardOwnership(false);
    else if (event.button === 0 && inStudio(document.activeElement)) {
      const button = event.target?.closest?.('button[data-key]');
      // The donor prevents pointer default before claiming keyboard ownership.
      // Move focus explicitly so a previously edited Studio field can yield it.
      if (button && keyButtons.get(button.dataset.key) === button) button.focus({preventScroll: true});
    }
  }, {capture: true});

  function completeCapture(sample) {
    if (!capturePending) return;
    const pending = capturePending;
    capturePending = null;
    clearTimeout(pending.timer);
    pending.resolve(sample);
  }

  function failRenderer(message) {
    fatalError = String(message || 'Renderer worker failed').slice(0, 240);
    runtimeReady = false;
    invalidateSampling();
    completeCapture(null);
    syncRendererVisibility();
  }

  function invalidateSampling() {
    ledCache = null;
    sampledFrame = -1;
    // An already-started terminal write belongs to the previous geometry or
    // visibility epoch. Its later callback must not make stale cells live again.
    invalidatedAtFrame = metrics.presentedFrames + (terminalWriting ? 1 : 0);
  }

  function discardQueuedFrame() {
    if (latestFrame === null) return;
    latestFrame = null;
    metrics.droppedFrames++;
    terminalElement.dataset.droppedFrames = String(metrics.droppedFrames);
    worker.postMessage({type: 'framePresented'});
  }

  function syncRendererVisibility(force = false) {
    const visible = pageActive && document.visibilityState === 'visible' && fatalError === null;
    if (!force && visible === visibilitySent) return;
    if (visible !== visibilitySent) {
      visibilityGeneration++;
      invalidateSampling();
      completeCapture(null);
    }
    visibilitySent = visible;
    // Pause before acknowledging a discarded queued frame, so the worker cannot
    // flush an obsolete pending frame in response to that acknowledgement.
    worker.postMessage({type: 'pocketVisibility', visible, generation: visibilityGeneration});
    if (!visible) discardQueuedFrame();
  }

  function sample(width, height, filtered = false) {
    if (!runtimeReady || visibilitySent === false || !metrics.presentedFrames || metrics.presentedFrames <= invalidatedAtFrame
        || terminalWriting || liveResizing) return null;
    try {
      return sampleTerminalGrid(terminal, width, height, {filtered});
    } catch {
      samplingErrors++;
      return null;
    }
  }

  function refreshLed(now = performance.now()) {
    if (ledCache && (ledCache.columns !== terminal.cols || ledCache.rows !== terminal.rows)) {
      ledCache = null;
      sampledFrame = -1;
    }
    if (metrics.presentedFrames === sampledFrame || now - sampledAt < 90 && ledCache) return;
    const result = sample(8, 8, true);
    if (result) {
      ledCache = {...result, columns: terminal.cols, rows: terminal.rows};
      sampledFrame = metrics.presentedFrames;
      sampledAt = now;
    }
  }

  function capture() {
    return sample(Math.min(320, terminal.cols), Math.min(240, terminal.rows));
  }

  function captureAsync(timeoutMs = 1500) {
    const immediate = capture();
    if (immediate || !runtimeReady || visibilitySent === false) return Promise.resolve(immediate);
    if (capturePending) return capturePending.promise;
    const timeout = Number.isFinite(timeoutMs) ? Math.max(100, Math.min(3000, timeoutMs)) : 1500;
    const pending = {};
    pending.promise = new Promise(resolve => { pending.resolve = resolve; });
    pending.timer = setTimeout(() => completeCapture(null), timeout);
    capturePending = pending;
    return pending.promise;
  }

  function fitWorkspace() {
    const studio = document.getElementById('pocket-controller');
    if (innerWidth <= 760 && !visualMaximized && studio?.classList.contains('collapsed')
        && document.body.classList.contains('pocket-studio-layout')) {
      const bottom = studio.getBoundingClientRect().top - 8;
      for (const panel of [controlsWindow, energyPanel, lutWindow]) {
        if (panel.hidden || panel.classList.contains('is-dragging')) continue;
        const rect = panel.getBoundingClientRect();
        if (!rect.height) continue;
        const current = windowPositions.get(panel) ?? {x: rect.left + rect.width / 2, y: rect.top + rect.height / 2};
        const minY = rect.height / 2 + 4, maxY = Math.max(minY, bottom - rect.height / 2);
        const y = Math.max(minY, Math.min(maxY, current.y));
        if (Math.abs(y - current.y) > .5) setWindowCenter(panel, current.x, y);
      }
    }
    fitTerminal('resizeCommit', visualMaximized && visualFixedDimensions ? visualFixedDimensions : null);
  }

  // A write may finish between Studio animation ticks. Cache only after parsing
  // and the donor's complete-frame callback, never midway through an ANSI frame.
  terminal.onWriteParsed?.(() => {
    queueMicrotask(() => {
      refreshLed();
      if (capturePending) {
        const result = capture();
        if (result) completeCapture(result);
      }
    });
  });
  terminal.onResize?.(() => {
    geometryGeneration++;
    invalidateSampling();
    discardQueuedFrame();
  });
  const donorReceiveFrame = receiveFrame;
  receiveFrame = frame => {
    if (visibilitySent === false) {
      metrics.receivedFrames++;
      metrics.droppedFrames++;
      terminalElement.dataset.receivedFrames = String(metrics.receivedFrames);
      terminalElement.dataset.droppedFrames = String(metrics.droppedFrames);
      worker.postMessage({type: 'framePresented'});
      return;
    }
    donorReceiveFrame(frame);
  };
  worker.addEventListener('message', ({data}) => {
    if (data?.type === 'frame' && visibilitySent !== false && !liveResizing) {
      // The donor listener enqueues this frame for requestAnimationFrame. This
      // listener runs in the same message dispatch, before that write can start.
      // A posted frame may predate a resize or an entire hide/show cycle.
      const state = data.pocketFrameState;
      if (state?.columns !== terminal.cols || state?.lines !== terminal.rows
          || state?.geometryGeneration !== geometryGeneration
          || state?.visibilityGeneration !== visibilityGeneration) discardQueuedFrame();
    }
    if (data?.type === 'pocketMotionExpired') expiredMotionCount++;
    if (data?.type === 'controlError') {
      controlErrors++;
      lastControlError = String(data.message ?? '').slice(0, 240);
    }
    if (data?.type === 'error') failRenderer(data.message);
    if (data?.type === 'pocketRenderState'
        && ['visible', 'resizePaused', 'paused'].every(key => typeof data[key] === 'boolean')) {
      scheduling = {visible: data.visible, resizePaused: data.resizePaused, paused: data.paused,
        producedFramesAtChange: Number.isSafeInteger(data.producedFramesAtChange) && data.producedFramesAtChange >= 0
          ? data.producedFramesAtChange : null};
    }
    if (data?.type === 'ready') {
      fatalError = null;
      // The donor's first-fit can race its async worker startup. Commit the
      // actual terminal grid now; otherwise a final column can remain blank.
      fitWorkspace();
      syncRendererVisibility(true);
    }
  });
  worker.addEventListener('error', event => failRenderer(event.message || 'Renderer worker encountered an uncaught error'));
  worker.addEventListener('messageerror', () => failRenderer('Renderer worker message could not be decoded'));
  document.addEventListener('visibilitychange', () => syncRendererVisibility());
  window.addEventListener('pagehide', () => { pageActive = false; syncRendererVisibility(); });
  window.addEventListener('pageshow', () => { pageActive = true; syncRendererVisibility(); });

  window.__pocketPlasmaBridge = Object.freeze({
    get ready() { return runtimeReady; },
    motion(data) {
      if (!runtimeReady || visibilitySent === false || !validMotion(data)) return false;
      // Copy only the typed transient payload, not arbitrary caller properties.
      const {x, y, twist, magnitude} = data;
      worker.postMessage({type: 'pocketMotion', motion: {x, y, twist, magnitude}});
      return true;
    },
    composition(mode, intensity, scale) {
      if (!runtimeReady || !validComposition(mode, intensity, scale)) return false;
      worker.postMessage({type: 'pocketComposition', mode, intensity, scale});
      return true;
    },
    command(action) {
      const key = action === 'randomize' ? 'P' : action === 'next' ? 'I' : action === 'previous' ? 'K' : null;
      if (!key || !runtimeReady) return false;
      worker.postMessage({type: 'pocketCommand', key});
      return true;
    },
    sampleLed() {
      const now = performance.now();
      refreshLed(now);
      return ledCache && now - sampledAt <= MOTION_TTL_MS ? ledCache.rgb.slice() : null;
    },
    capture,
    captureAsync,
    fitWorkspace,
    diagnostics() {
      const now = performance.now();
      return {
        ready: runtimeReady,
        lifecycle: {state: fatalError ? 'failed' : runtimeReady ? 'ready' : 'starting', error: fatalError},
        fatalError,
        scheduling: scheduling ? {...scheduling} : null,
        presentedFrames: metrics.presentedFrames,
        terminalWriteMs: metrics.terminalWriteMs,
        renderer: metrics.worker?.pocket ?? null,
        expiredMotionCount,
        controlErrors,
        lastControlError,
        ledSample: {
          source: ledCache && now - sampledAt <= MOTION_TTL_MS ? 'live-xterm-background' : 'unavailable',
          ageMs: ledCache ? Math.max(0, now - sampledAt) : null,
          frame: sampledFrame,
          inspectedCells: ledCache?.inspectedCells ?? 0,
          filtered: true,
          errors: samplingErrors,
        },
      };
    },
  });
  syncRendererVisibility();
})();
