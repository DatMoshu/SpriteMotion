import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { conflicts, fitOf, matches, stackOrder } from './outfit.mjs';
const order = JSON.parse(readFileSync(new URL('../../../games/ultima-online/equipment/layers.json', import.meta.url))).draw_order;

test('the cloak is under everything only when the character faces the viewer', () => {
  assert.equal(stackOrder(['Shirt', 'Cloak', 'Hair'], order, 0)[0], 'Cloak');
  assert.equal(stackOrder(['Cloak', 'Shirt', 'Hair'], order, 3).at(-1), 'Cloak');
  assert.equal(stackOrder(['TwoHanded', 'Cloak', 'Helm'], order, 5).at(-1), 'Cloak');
});
test('two-handed weapons and one-handed weapons exclude each other; a shield does not', () => {
  assert.deepEqual(conflicts({ slot: 'TwoHanded', held: 'polearm' }, [{ slot: 'OneHanded', held: 'weapon1h' }, { slot: 'Cloak' }]), ['OneHanded']);
  assert.deepEqual(conflicts({ slot: 'OneHanded', held: 'weapon1h' }, [{ slot: 'TwoHanded', held: 'bow' }]), ['TwoHanded']);
  assert.deepEqual(conflicts({ slot: 'TwoHanded', held: 'shield' }, [{ slot: 'OneHanded', held: 'weapon1h' }]), []);
});
test('saved fit values replace the defaults one by one', () => {
  assert.deepEqual(fitOf({ scale: 1.1, offset: [0, 0, .02] }, { scale: 1.3 }), { offset: [0, 0, .02], rotate: [0, 0, 0], scale: 1.3, depth_scale: 1 });
});
test('search and filters', () => {
  const cloak = { title: 'Cloak', file: 'Others/h_male_cloak_lod2.grn', slot: 'Cloak', kind: 'clothing', sex: 'male', equip: true, notes: [] };
  assert.ok(matches(cloak, { text: 'cloak male', kind: 'wear' })); assert.ok(!matches(cloak, { text: 'plate' })); assert.ok(!matches(cloak, { sex: 'female' }));
  assert.ok(!matches(cloak, { kind: 'problem' })); assert.ok(matches({ ...cloak, kind: 'damaged', equip: false }, { kind: 'problem' }));
});
