import assert from 'node:assert/strict';
import test from 'node:test';
import {DEFAULT_PRESET, LIBRARY_KEY, PresetLibrary, parsePreset, presetFile} from '../web/pocket/studio.mjs';

// A synchronous Storage boundary shared by actual library instances. Failures
// and external raw changes are explicit; this does not model atomic tab writes.
function storage(initial = null) {
  let raw = initial;
  return {
    readFailure: false, writeFailure: false, reads: 0, writeAttempts: 0,
    get raw() { return raw; },
    set raw(value) { raw = value; },
    getItem(key) {
      assert.equal(key, LIBRARY_KEY); this.reads++;
      if (this.readFailure) throw new Error('Synthetic read unavailable');
      return raw;
    },
    setItem(key, value) {
      assert.equal(key, LIBRARY_KEY); this.writeAttempts++;
      if (this.writeFailure) throw new Error('Synthetic quota exceeded');
      raw = String(value);
    },
  };
}
const names = library => library.entries.map(entry => entry.name);
const exported = entry => parsePreset(JSON.stringify(presetFile(entry.name, entry.preset)));
function seeded() {
  const disk = storage(), library = new PresetLibrary(disk);
  const alpha = library.save('Alpha', DEFAULT_PRESET, {now: 100});
  library.save('Beta', DEFAULT_PRESET, {now: 200});
  return {disk, alpha};
}

test('a stale save preserves external bytes and exportable local work, and conflict stays latched', () => {
  const disk = storage(), first = new PresetLibrary(disk), second = new PresetLibrary(disk);
  first.save('External', {...DEFAULT_PRESET, composition: 3}, {now: 100});
  const acceptedElsewhere = disk.raw;
  const local = second.save('Local', {...DEFAULT_PRESET, composition: 7}, {now: 200});
  assert.equal(disk.raw, acceptedElsewhere);
  assert.deepEqual(names(new PresetLibrary(disk)), ['External']);
  assert.equal(second.persisted, false);
  assert.equal(second.storageIssue, 'conflict');
  assert.deepEqual(names(second), ['Local']);
  assert.equal(exported(local).preset.composition, 7);
  // Even restoring the old accepted bytes must not authorize a retry from the
  // conflicted instance; a fresh instance is the explicit recovery boundary.
  disk.raw = null;
  assert.equal(second.flush(), false);
  assert.equal(disk.raw, null);
  disk.raw = acceptedElsewhere;
  second.save('Local revision', {...DEFAULT_PRESET, composition: 8}, {id: local.id, now: 300});
  assert.equal(disk.raw, acceptedElsewhere);
  const fresh = new PresetLibrary(disk);
  fresh.save('Fresh session', DEFAULT_PRESET, {now: 400});
  assert.deepEqual(names(new PresetLibrary(disk)), ['External', 'Fresh session']);
  assert.equal(exported(second.entries[0]).preset.composition, 8);
});

test('stale deletion and undo cannot erase another instance\'s new preset', () => {
  const {disk, alpha} = seeded(), first = new PresetLibrary(disk), stale = new PresetLibrary(disk);
  first.save('Gamma', DEFAULT_PRESET, {now: 300});
  const external = disk.raw, removed = stale.remove(alpha.id);
  assert.equal(disk.raw, external);
  assert.deepEqual(names(stale), ['Beta']);
  assert.equal(stale.persisted, false);
  assert.equal(stale.storageIssue, 'conflict');
  assert.equal(exported(removed).name, 'Alpha');
  assert.doesNotThrow(() => stale.restore(removed));
  assert.deepEqual(names(stale), ['Beta', 'Alpha']);
  assert.equal(disk.raw, external);
  assert.deepEqual(names(new PresetLibrary(disk)), ['Alpha', 'Beta', 'Gamma']);
});

test('a stale save cannot resurrect an externally deleted preset', () => {
  const {disk, alpha} = seeded(), first = new PresetLibrary(disk), stale = new PresetLibrary(disk);
  first.remove(alpha.id);
  const external = disk.raw;
  stale.save('Gamma', DEFAULT_PRESET, {now: 300});
  assert.equal(disk.raw, external);
  assert.deepEqual(names(new PresetLibrary(disk)), ['Beta']);
  assert.deepEqual(names(stale), ['Alpha', 'Beta', 'Gamma']);
  assert.equal(stale.storageIssue, 'conflict');
});

test('failed initial reads stay blocked even when storage later becomes readable', () => {
  for (const initial of [null, seeded().disk.raw]) {
    const disk = storage(initial); disk.readFailure = true;
    const local = new PresetLibrary(disk);
    local.save('Local', DEFAULT_PRESET, {now: 300});
    disk.readFailure = false;
    assert.equal(local.flush(), false);
    assert.equal(disk.raw, initial);
    assert.equal(disk.writeAttempts, 0);
    assert.equal(local.storageIssue, 'unavailable');
    assert.equal(exported(local.entries[0]).name, 'Local');
    const fresh = new PresetLibrary(disk);
    fresh.save('Fresh', DEFAULT_PRESET, {now: 400});
    assert.equal(fresh.persisted, true);
    assert.equal(names(new PresetLibrary(disk)).at(-1), 'Fresh');
  }
});

test('malformed initial libraries stay intact and cannot become an overwrite baseline', () => {
  for (const invalid of ['', '{', 'null', '{"schema":"pocket-studio-library-v1","entries":[{}]}']) {
    const disk = storage(invalid), local = new PresetLibrary(disk);
    const entry = local.save('Exportable', DEFAULT_PRESET, {now: 300});
    assert.equal(disk.raw, invalid);
    assert.equal(local.storageIssue, 'invalid');
    assert.equal(local.persisted, false);
    assert.equal(exported(entry).name, 'Exportable');
    const repaired = seeded().disk.raw;
    disk.raw = repaired;
    assert.equal(local.flush(), false);
    assert.equal(disk.raw, repaired);
    assert.equal(disk.writeAttempts, 0);
    assert.deepEqual(names(new PresetLibrary(disk)), ['Alpha', 'Beta']);
  }
});

test('quota recovery retries only against the last successfully accepted snapshot', () => {
  const disk = storage(), local = new PresetLibrary(disk);
  disk.writeFailure = true;
  local.save('First local', DEFAULT_PRESET, {now: 100});
  assert.equal(disk.raw, null);
  assert.equal(local.storageIssue, 'write-failed');
  disk.writeFailure = false;
  assert.equal(local.flush(), true);
  assert.equal(local.storageIssue, null);
  assert.deepEqual(names(new PresetLibrary(disk)), ['First local']);
  disk.writeFailure = true;
  local.save('Unwritten local', DEFAULT_PRESET, {now: 200});
  disk.writeFailure = false;
  const external = new PresetLibrary(disk);
  external.save('External addition', DEFAULT_PRESET, {now: 300});
  const externalText = disk.raw;
  assert.equal(local.flush(), false);
  assert.equal(disk.raw, externalText);
  assert.equal(local.storageIssue, 'conflict');
  assert.deepEqual(names(local), ['First local', 'Unwritten local']);
});

test('a later read failure is not a conflict and can recover only with unchanged stored data', () => {
  const {disk} = seeded(), local = new PresetLibrary(disk), before = disk.raw;
  disk.readFailure = true;
  local.save('Local', DEFAULT_PRESET, {now: 300});
  assert.equal(local.storageIssue, 'unavailable');
  assert.equal(disk.raw, before);
  disk.readFailure = false;
  assert.equal(local.flush(), true);
  assert.equal(local.storageIssue, null);
  assert.deepEqual(names(new PresetLibrary(disk)), ['Alpha', 'Beta', 'Local']);
});
