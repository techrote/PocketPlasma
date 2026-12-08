/* Run the pinned donor's real keyboard/pointer handlers with the staged
 * ownership adapter. DOM focus and event ordering are simulated explicitly;
 * the browser interaction fixture exercises the same handoff with real DOM.
 */
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const donor = readFileSync(new URL('../vendor/plasmaterm/web/plasma-browser.js', import.meta.url), 'utf8');
const adapter = readFileSync(new URL('../web/pocket/runtime-hook.js', import.meta.url), 'utf8');

function between(source, first, last) {
  const start = source.indexOf(first), end = source.indexOf(last, start);
  assert.ok(start >= 0 && end > start, `source boundaries exist: ${first}`);
  return source.slice(start, end);
}

function events() {
  const listeners = new Map();
  return {
    addEventListener(name, callback, options = {}) {
      if (!listeners.has(name)) listeners.set(name, []);
      listeners.get(name).push({callback, capture: options === true || Boolean(options.capture)});
    },
    emit(name, event, capture = null) {
      for (const listener of listeners.get(name) ?? []) {
        if (capture === null || listener.capture === capture) listener.callback(event);
      }
    },
  };
}

function inputHost() {
  const document = {...events(), activeElement: null, visibilityState: 'visible', hasFocus: () => true};
  const window = events(), messages = [], animationFrames = [];
  const studioRoot = {};
  function element({studio = false, input = false, key = null, parent = null} = {}) {
    const classes = new Set(), captured = new Set();
    const value = {
      ...events(), dataset: key === null ? {} : {key}, focusCalls: [],
      closest(selector) {
        if (selector === '#pocket-controller') return studio ? studioRoot : parent?.closest(selector) ?? null;
        if (selector === 'button[data-key]') return key === null ? parent?.closest(selector) ?? null : value;
        return null;
      },
      matches: selector => selector === 'input, select, textarea' && input,
      classList: {add: item => classes.add(item), remove: item => classes.delete(item)},
      setPointerCapture: id => captured.add(id), hasPointerCapture: id => captured.has(id),
      releasePointerCapture: id => captured.delete(id),
      getBoundingClientRect: () => ({left: 10, top: 10, right: 50, bottom: 50}),
      focus(options) {
        value.focusCalls.push(options);
        const previous = document.activeElement;
        document.activeElement = value;
        if (previous !== value) {
          document.emit('focusout', {target: previous});
          document.emit('focusin', {target: value});
          value.emit('focusin', {target: value});
        }
      },
    };
    return value;
  }
  const studioInput = element({studio: true, input: true});
  const studioButton = element({studio: true});
  const keyButton = element({key: 'W'}), keyLabel = element({parent: keyButton});
  const unrelatedButton = element(), unregisteredKey = element({key: 'W'});
  const terminalElement = element();
  const context = vm.createContext({
    document, window, terminalElement, terminal: {focus: () => terminalElement.focus()},
    worker: {postMessage: message => messages.push(structuredClone(message))},
    ownsKeyboard: true, heldKeys: new Set(), suppressedUntilRelease: new Set(), activeKeySources: new Map(),
    keyButtons: new Map([['W', keyButton]]), COMMAND_KEYS: new Set(['W']),
    PARAMETER_KEYS: new Set(['W']), DIGIT_KEYS: new Set(), lutWindow: {contains: () => false},
    requestAnimationFrame: callback => animationFrames.push(callback),
  });
  vm.runInContext(between(donor, 'function setKeyboardOwnership(owned)', 'new ResizeObserver('), context);
  vm.runInContext(between(adapter, '  const inStudio =', '  function completeCapture('), context);

  function pointer(type, target = keyLabel, options = {}) {
    const event = {target, button: 0, pointerId: 7, clientX: 20, clientY: 20,
      defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, ...options};
    document.emit(type, event, true);
    (target === keyLabel ? keyButton : target).emit(type, event);
    document.emit(type, event, false);
    return event;
  }
  function keyboard(type, key, target = document.activeElement) {
    const event = {target, key, repeat: false, preventDefault() { this.defaultPrevented = true; }};
    window.emit(type, event, true);
    target.emit(type, event);
    return event;
  }
  return {context, document, window, messages, studioInput, studioButton, keyButton, keyLabel,
    unrelatedButton, unregisteredKey, pointer, keyboard,
    keys: () => messages.filter(message => message.type === 'key'),
    flushFocus: () => { while (animationFrames.length) animationFrames.shift()(); }};
}

test('primary Keybed pointer transfers Studio focus before donor preventDefault and sends down/up', () => {
  const host = inputHost();
  host.studioInput.focus();
  assert.equal(host.context.ownsKeyboard, false);
  const event = host.pointer('pointerdown'); // The key label is nested in the already-open button.
  assert.equal(event.defaultPrevented, true);
  assert.deepEqual(host.keys().map(({action, key}) => ({action, key})), [{action: 'down', key: 'W'}]);
  assert.equal(host.document.activeElement, host.keyButton);
  assert.equal(host.keyButton.focusCalls.at(-1)?.preventScroll, true);
  assert.equal(host.keyButton.hasPointerCapture(7), true);
  host.pointer('pointerup');
  assert.deepEqual(host.keys().map(({action, key}) => ({action, key})), [
    {action: 'down', key: 'W'}, {action: 'up', key: 'W'},
  ]);
  assert.equal(host.context.heldKeys.size, 0);
  assert.equal(host.keyButton.hasPointerCapture(7), false);
});

test('Keybed handoff retains donor pointer cancellation and focus-loss release semantics', () => {
  for (const release of ['pointercancel', 'pointermove', 'studio-focus']) {
    const host = inputHost();
    host.studioInput.focus();
    host.pointer('pointerdown');
    assert.equal(host.context.heldKeys.has('W'), true);
    if (release === 'studio-focus') {
      host.studioInput.focus();
      assert.equal(host.context.ownsKeyboard, false);
      assert.deepEqual(host.messages.at(-1), {type: 'focus', owned: false});
      host.pointer('pointerup');
    } else {
      host.pointer(release, host.keyLabel, {clientX: 99});
      assert.equal(host.keys().at(-1).action, 'up');
    }
    assert.equal(host.context.heldKeys.size, 0);
    assert.equal(host.context.activeKeySources.size, 0);
    assert.equal(host.keyButton.hasPointerCapture(7), false);
  }
});

test('Studio editing and controls retain keyboard ownership until an intentional donor handoff', () => {
  const host = inputHost();
  for (const control of [host.studioInput, host.studioButton]) {
    control.focus();
    host.context.setKeyboardOwnership(true);
    host.keyboard('keydown', 'w');
    host.keyboard('keyup', 'w');
    host.flushFocus();
    assert.equal(host.context.ownsKeyboard, false);
    assert.equal(host.document.activeElement, control);
    assert.deepEqual(host.keys(), []);
  }
});

test('secondary or unrelated pointer presses do not steal Studio focus', () => {
  const host = inputHost();
  host.studioInput.focus();
  host.pointer('pointerdown', host.keyLabel, {button: 2});
  host.pointer('pointerdown', host.unrelatedButton);
  host.pointer('pointerdown', host.unregisteredKey);
  assert.equal(host.document.activeElement, host.studioInput);
  assert.equal(host.context.ownsKeyboard, false);
  assert.deepEqual(host.keys(), []);
  assert.equal(host.keyButton.focusCalls.length, 0);
});
