// Pure outfit rules, tested with node. The draw order comes from games/ultima-online/equipment/layers.json.
const NAMES = ['SE', 'S', 'SW', 'W', 'NW', 'N', 'NE', 'E'];
const BOTH_HANDS = new Set(['polearm', 'axe2h', 'bow']);

// Slots from the first drawn to the last drawn for a facing (0 to 7).
export function stackOrder(slots, order, facing) {
  const list = order.facings?.[NAMES[facing]] || order.default;
  return [...slots].sort((a, b) => list.indexOf(a) - list.indexOf(b));
}
// Slots that must come off when `item` is equipped: a two-handed weapon and a one-handed one exclude each other.
export function conflicts(item, worn) {
  return worn.filter(w => w.slot !== item.slot && ((BOTH_HANDS.has(item.held) && w.slot === 'OneHanded') || (item.slot === 'OneHanded' && BOTH_HANDS.has(w.held)))).map(w => w.slot);
}
// Saved values replace the mapping's defaults, as in common/web/fit-rules.mjs.
export function fitOf(part, fit = {}) {
  return { offset: fit.offset ?? part.offset ?? [0, 0, 0], rotate: fit.rotate ?? part.rotate ?? [0, 0, 0], scale: fit.scale ?? part.scale ?? 1, depth_scale: fit.depth_scale ?? part.depth_scale ?? 1 };
}
export function matches(entry, { text = '', kind = 'all', slot = '', sex = '' }) {
  const problem = entry.kind === 'damaged' || entry.kind === 'empty' || entry.notes.length > 0;
  if (kind === 'wear' ? !entry.equip : kind === 'problem' ? !problem : kind !== 'all' && entry.kind !== kind) return false;
  if (slot && entry.slot !== slot) return false;
  if (sex && entry.sex && entry.sex !== sex) return false;
  const words = text.toLowerCase().split(/\s+/).filter(Boolean), hay = `${entry.title} ${entry.file} ${entry.slot || ''} ${entry.kind}`.toLowerCase();
  return words.every(w => hay.includes(w));
}
