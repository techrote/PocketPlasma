/* POCKETPLASMA_WEBGL_EXPERIMENT_V1: never included by ordinary staging. */
const { createGraphicsController: pocketCreateGraphics } = await import('./pocket-graphics/graphics.mjs');
window.__pocketGraphics = pocketCreateGraphics(terminal, {
  load: () => import('./assets/webgl/addon-webgl.mjs'),
  changed: detail => {
    window.dispatchEvent(new CustomEvent('pocketgraphicschange', { detail }));
    // DOM and WebGL round cell widths differently. Refit the existing workspace
    // after a completed switch, preserving the donor's explicit Stage grid.
    if (!detail.pending && detail.active !== 'unavailable')
      queueMicrotask(() => window.__pocketPlasmaBridge.fitWorkspace());
  },
});
// Explicit per-page opt-in. No saved preference, automatic retry or GPU flags.
if (new URLSearchParams(location.search).get('graphics') === 'webgl')
  void window.__pocketGraphics.select('webgl');
