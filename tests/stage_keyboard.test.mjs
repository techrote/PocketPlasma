import assert from 'node:assert/strict';
import test from 'node:test';
import {installStageEscape} from '../web/pocket/stage-keyboard.mjs';

function key(target, type, value = 'Escape', repeat = false) {
  const event = new Event(type, {cancelable: true});
  Object.defineProperties(event, {key: {value}, repeat: {value: repeat}});
  target.dispatchEvent(event);
  return event;
}

function fixture() {
  const target = new EventTarget(), calls = [];
  let stage = false;
  const remove = installStageEscape(target, {
    isStageActive: () => stage,
    exitStage: () => { calls.push('exit'); stage = false; },
  });
  // Model the donor and a descendant editor after the early capture adapter.
  target.addEventListener('keydown', event => {
    if (event.key === 'Escape') calls.push('donor reset');
  }, {capture: true});
  target.addEventListener('keydown', event => {
    if (event.key === 'Escape') calls.push('editor escape');
  });
  return {target, calls, remove, enter: () => { stage = true; }};
}

test('Stage Escape exits once and blocks donor/editor reset through held-key repeats', () => {
  const host = fixture(); host.enter();
  assert.equal(key(host.target, 'keydown').defaultPrevented, true);
  key(host.target, 'keydown', 'Escape', true);
  key(host.target, 'keydown', 'Escape', true);
  assert.deepEqual(host.calls, ['exit']);
  assert.equal(key(host.target, 'keyup').defaultPrevented, true);
  assert.equal(key(host.target, 'keydown').defaultPrevented, false);
  assert.deepEqual(host.calls, ['exit', 'donor reset', 'editor escape']);
});

test('non-Stage keys pass through and a fresh press cannot remain trapped after lost keyup', () => {
  const host = fixture(); host.enter();
  assert.equal(key(host.target, 'keydown', 'ArrowRight').defaultPrevented, false);
  assert.deepEqual(host.calls, []);
  key(host.target, 'keydown');
  key(host.target, 'keydown'); // A new press from a host that omitted keyup.
  assert.deepEqual(host.calls, ['exit', 'donor reset', 'editor escape']);
  host.enter(); key(host.target, 'keydown');
  host.target.dispatchEvent(new Event('blur'));
  assert.equal(key(host.target, 'keyup').defaultPrevented, false);
});

test('removing the Stage adapter restores ordinary key dispatch', () => {
  const host = fixture(); host.enter(); host.remove();
  assert.equal(key(host.target, 'keydown').defaultPrevented, false);
  assert.deepEqual(host.calls, ['donor reset', 'editor escape']);
});
