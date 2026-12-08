// A static dependency of the staged browser module: install before its donor
// window capture listener, whose ordinary Escape action resets the workspace.
export function installStageEscape(target, {isStageActive, exitStage}) {
  let handledEscape = false;
  const consume = event => { event.preventDefault(); event.stopImmediatePropagation(); };
  const keydown = event => {
    if (event.key !== 'Escape') return;
    // A fresh press also recovers if the previous keyup was lost by the host.
    if (!event.repeat) handledEscape = false;
    if (!handledEscape && !isStageActive()) return;
    consume(event);
    if (!handledEscape) { handledEscape = true; exitStage(); }
  };
  const keyup = event => {
    if (event.key !== 'Escape' || !handledEscape) return;
    consume(event); handledEscape = false;
  };
  const blur = () => { handledEscape = false; };
  target.addEventListener('keydown', keydown, {capture: true});
  target.addEventListener('keyup', keyup, {capture: true});
  target.addEventListener('blur', blur);
  return () => {
    target.removeEventListener('keydown', keydown, {capture: true});
    target.removeEventListener('keyup', keyup, {capture: true});
    target.removeEventListener('blur', blur);
  };
}

if (typeof window !== 'undefined' && typeof document !== 'undefined') {
  installStageEscape(window, {
    isStageActive: () => Boolean(document.getElementById('pp-stage-exit'))
      && document.getElementById('visual-mode')?.getAttribute('aria-pressed') === 'true',
    exitStage: () => document.getElementById('pp-stage-exit')?.click(),
  });
}
