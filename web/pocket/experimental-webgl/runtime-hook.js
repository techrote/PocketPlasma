/* POCKETPLASMA_WEBGL_EXPERIMENT_V1: never included by ordinary staging. */
const { createGraphicsController: pocketCreateGraphics } = await import('./pocket-graphics/graphics.mjs');
window.__pocketGraphics = pocketCreateGraphics(terminal, {
  load: () => import('./assets/webgl/addon-webgl.mjs'),
  changed: detail => window.dispatchEvent(new CustomEvent('pocketgraphicschange', { detail })),
});
// Explicit per-page opt-in. No saved preference, automatic retry or GPU flags.
if (new URLSearchParams(location.search).get('graphics') === 'webgl')
  void window.__pocketGraphics.select('webgl');
