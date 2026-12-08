/* Typed, transient controls shared by the browser and its renderer worker. */
export const MOTION_TTL_MS = 750;
export const COMPOSITION_COUNT = 12;

export function validMotion(motion) {
  return Boolean(motion && ['x', 'y', 'twist', 'magnitude'].every(key =>
    typeof motion[key] === 'number' && Number.isFinite(motion[key]) && Math.abs(motion[key]) <= 1)
    && motion.magnitude >= 0);
}

export function validComposition(mode, intensity, scale) {
  return Number.isInteger(mode) && mode >= 0 && mode < COMPOSITION_COUNT
    && typeof intensity === 'number' && Number.isFinite(intensity) && intensity >= 0 && intensity <= 2
    && typeof scale === 'number' && Number.isFinite(scale) && scale >= .5 && scale <= 2;
}

/* One timer, regardless of sensor frequency. Invalid traffic cannot renew it. */
export class MotionLease {
  constructor(expire, {
    now = () => performance.now(),
    schedule = (callback, delay) => globalThis.setTimeout(callback, delay),
    cancel = timer => globalThis.clearTimeout(timer),
  } = {}) {
    this.expire = expire;
    this.now = now;
    this.schedule = schedule;
    this.cancel = cancel;
    this.last = null;
    this.timer = null;
    this.closed = false;
  }

  renew() {
    if (this.closed) return;
    this.last = this.now();
    if (this.timer === null) this.timer = this.schedule(() => this.check(), MOTION_TTL_MS);
  }

  check() {
    this.timer = null;
    if (this.closed || this.last === null) return;
    const remaining = MOTION_TTL_MS - Math.max(0, this.now() - this.last);
    if (remaining > 0) {
      this.timer = this.schedule(() => this.check(), remaining);
    } else {
      this.last = null;
      this.expire();
    }
  }

  close() {
    this.closed = true;
    this.last = null;
    if (this.timer !== null) this.cancel(this.timer);
    this.timer = null;
  }
}
