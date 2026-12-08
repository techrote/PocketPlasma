/* Optional experiment. Production staging does not copy or enable this module. */
export function createGraphicsController(terminal, { load, changed = () => {} } = {}) {
  if (!terminal || typeof terminal.loadAddon !== 'function' || typeof load !== 'function')
    throw new TypeError('A terminal and an explicit local addon loader are required');
  let generation = 0;
  let addon = null;
  let subscription = null;
  let pending = null;
  let disposed = false;
  const state = { requested: 'dom', active: 'dom', pending: false,
    contextLosses: 0, fallbacks: 0, lastError: null };
  const status = () => ({ ...state });
  const publish = () => { changed(status()); return status(); };
  const describe = error => String(error?.message || error || 'Graphics unavailable').slice(0, 512);

  function restoreDom() {
    const previous = addon;
    addon = null;
    subscription?.dispose();
    subscription = null;
    // The official addon's public dispose() restores xterm's original renderer.
    // No private terminal/core state is read or changed by this experiment.
    previous?.dispose();
    state.active = 'dom';
    if (terminal.rows > 0) terminal.refresh(0, terminal.rows - 1);
  }

  function fallback(error) {
    generation += 1;
    state.pending = false;
    pending = null;
    state.fallbacks += 1;
    state.lastError = describe(error);
    try { restoreDom(); }
    catch (restoreError) {
      state.active = 'unavailable';
      state.lastError += '; restore failed: ' + describe(restoreError);
    }
    return publish();
  }

  function select(renderer) {
    if (renderer !== 'dom' && renderer !== 'webgl')
      return Promise.reject(new RangeError('Renderer must be dom or webgl'));
    if (disposed) return Promise.reject(new Error('Graphics controller has been disposed'));
    state.requested = renderer;
    if (renderer === 'dom') {
      generation += 1;
      state.pending = false;
      pending = null;
      state.lastError = null;
      try { restoreDom(); }
      catch (error) { return Promise.resolve(fallback(error)); }
      return Promise.resolve(publish());
    }
    if (state.active === 'webgl') return Promise.resolve(status());
    if (pending) return pending;
    const request = ++generation;
    state.pending = true;
    state.lastError = null;
    publish();
    pending = Promise.resolve().then(load).then(({ WebglAddon }) => {
      if (disposed || generation !== request) return status();
      if (typeof WebglAddon !== 'function') throw new TypeError('Local WebGL addon export is unavailable');
      addon = new WebglAddon();
      subscription = addon.onContextLoss(() => {
        if (disposed || generation !== request) return;
        state.contextLosses += 1;
        fallback(new Error('WebGL context was lost; xterm DOM renderer restored'));
      });
      terminal.loadAddon(addon);
      if (generation !== request) return status();
      state.active = 'webgl';
      state.pending = false;
      pending = null;
      return publish();
    }).catch(error => generation === request ? fallback(error) : status());
    return pending;
  }

  function dispose() {
    if (disposed) return;
    generation += 1;
    disposed = true;
    state.requested = 'dom';
    state.pending = false;
    pending = null;
    try { restoreDom(); }
    catch (error) { state.active = 'unavailable'; state.lastError = describe(error); }
    publish();
  }

  return Object.freeze({ select, status, dispose });
}
