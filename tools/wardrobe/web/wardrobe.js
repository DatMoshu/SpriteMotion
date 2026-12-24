// Wardrobe: browse models, dress the animated UO character, save and export. Rules shared with the build:
// the fit is applied as in the Fit Lab, and layers are stacked in the client's draw order for the current facing.
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { EditHistory, clone, same } from './history.mjs';
import { matches, stackOrder, conflicts, fitOf } from './outfit.mjs';

const $ = id => document.getElementById(id);
const FACINGS = [['SE', 'toward you'], ['S', 'down-left'], ['SW', 'left'], ['W', 'up-left'], ['NW', 'away'], ['N', 'up-right'], ['NE', 'right'], ['E', 'down-right']];
const CORE = [0, 4, 9, 17, 22, 25], PX = 36;
const loader = new GLTFLoader();
const C = new THREE.Matrix4().set(1, 0, 0, 0, 0, 0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 1), Cinv = C.clone().invert();   // Blender Z up <-> glTF Y up

const state = { layers: [], order: {}, items: new Map(), starters: [], worn: new Map(), selected: null, slot: null, action: 0, frame: 0, facing: 1, playing: true, mode: 'turn', manifest: null, run: -1 };
let doc = { schema: 'spritemotion.outfit', schema_version: 1, name: 'New outfit', skin: '#d9a27a', worn: [] }, savedDoc = clone(doc), history = new EditHistory(doc);

// ---------- talking to the server ----------
async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const data = await r.json().catch(() => ({ error: 'The Wardrobe server did not answer. Is its window still open?' }));
  if (!r.ok) throw Object.assign(new Error(data.error || `Request failed (${r.status})`), { status: r.status });
  return data;
}
const pause = ms => new Promise(r => setTimeout(r, ms));
async function finished(job, progress) {
  while (job.state === 'running') { await pause(400); job = await api('/api/job/' + job.id); progress?.(job); }
  if (job.state === 'failed') throw new Error(job.error);
  return job.result;
}
let toastTimer;
function toast(text, bad = false) { const t = $('toast'); t.textContent = text; t.dataset.state = bad ? 'bad' : ''; t.hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(() => t.hidden = true, bad ? 9000 : 4500); }
const guard = work => async (...a) => { try { await work(...a); } catch (e) { console.error(e); toast(e.message, true); } };

// ---------- character ----------
const view = { renderer: new THREE.WebGLRenderer({ canvas: $('view'), antialias: true, alpha: true }), scene: new THREE.Scene(), cam: new THREE.OrthographicCamera(-1, 1, 1, -1, .01, 100), game: new THREE.OrthographicCamera(-1, 1, 1, -1, .01, 100) };
view.renderer.setPixelRatio(Math.min(devicePixelRatio, 2)); view.renderer.autoClear = false;
view.scene.add(new THREE.HemisphereLight(0xffffff, 0x39424e, 1.7)); const sun = new THREE.DirectionalLight(0xffffff, 1.7); view.scene.add(sun);
const figure = new THREE.Group(); view.scene.add(figure);
const controls = new OrbitControls(view.cam, $('view')); controls.enablePan = false; controls.minZoom = .6; controls.maxZoom = 6;
const GAME = [176, 160], target = new THREE.WebGLRenderTarget(...GAME), pixels = new Uint8Array(GAME[0] * GAME[1] * 4);
target.texture.colorSpace = THREE.SRGBColorSpace;
// The build lets clothing sit up to a few centimetres inside the body part it covers. The same allowance here: the body's
// depth is moved 4 cm away from the viewer (orthographic cameras, near .01 and far 100).
const DEPTH = new THREE.MeshBasicMaterial({ colorWrite: false, side: THREE.DoubleSide });
DEPTH.onBeforeCompile = s => { s.vertexShader = s.vertexShader.replace('#include <project_vertex>', '#include <project_vertex>\n gl_Position.z += .0008;'); };
let body, bodyMesh, skinMaterial, mixer, clips = {};

async function loadPlayer(job) {
  $('stageNote').textContent = 'Preparing the character (first time only)…';
  if (job.state === 'running') await finished(job);
  state.manifest = await (await fetch('/media/player/manifest.json')).json();
  const g = await loader.loadAsync('/media/player/body.glb'); body = g.scene; figure.add(body); body.updateMatrixWorld(true);
  body.traverse(o => { if (o.isSkinnedMesh) bodyMesh = o; }); bodyMesh.frustumCulled = false;
  bodyMesh.material = skinMaterial = new THREE.MeshStandardMaterial({ color: doc.skin, roughness: .85 });
  mixer = new THREE.AnimationMixer(body); for (const c of g.animations) clips[c.name] = c;
  const cam = state.manifest.camera, M = C.clone().multiply(new THREE.Matrix4().set(...cam.matrix_world.flat()));
  for (const c of [view.cam, view.game]) M.decompose(c.position, c.quaternion, new THREE.Vector3());
  Object.assign(view.game, { left: -GAME[0] / 2 / PX, right: GAME[0] / 2 / PX, top: GAME[1] / 2 / PX, bottom: -GAME[1] / 2 / PX }); view.game.updateProjectionMatrix();
  sun.position.copy(view.game.position);
  const forward = new THREE.Vector3(0, 0, -1).applyQuaternion(view.cam.quaternion), centre = new THREE.Vector3(0, .92, 0);
  controls.target.copy(view.cam.position).addScaledVector(forward, centre.sub(view.cam.position).dot(forward)); view.cam.zoom = 1.25; resize(); controls.update();
  for (const a of state.manifest.actions) $('action').add(new Option(a.name.replace(/^\d+_/, '').replaceAll('_', ' ').replace(/^./, s => s.toUpperCase()), a.id));
  $('stageNote').textContent = ''; setAction(0);
}
function resize() {
  const r = $('stage').getBoundingClientRect(); view.renderer.setSize(r.width, r.height, false); const hh = 1.55, hw = hh * r.width / Math.max(r.height, 1);
  Object.assign(view.cam, { left: -hw, right: hw, top: hh, bottom: -hh }); view.cam.updateProjectionMatrix();
}
new ResizeObserver(resize).observe($('stage'));

const clean = n => n.replace(/[[\].:/]/g, '');
async function wear(fitted) {                     // fitted: the server's answer to Equip
  const g = await loader.loadAsync(fitted.url); g.scene.updateMatrixWorld(true);
  const index = Object.fromEntries(bodyMesh.skeleton.bones.map((b, i) => [b.name, i])), parts = [], v = new THREE.Vector3();
  g.scene.traverse(o => {
    if (!o.isSkinnedMesh) return;
    const geo = o.geometry.clone(), base = [], normals = [], nm = new THREE.Matrix3().getNormalMatrix(o.bindMatrix), si = geo.attributes.skinIndex;
    for (let i = 0; i < geo.attributes.position.count; i++) { base.push(v.fromBufferAttribute(geo.attributes.position, i).applyMatrix4(o.bindMatrix).clone()); normals.push(v.fromBufferAttribute(geo.attributes.normal, i).applyMatrix3(nm).normalize().clone()); }
    for (let i = 0; i < si.count; i++) for (let j = 0; j < 4; j++) si.setComponent(i, j, index[clean(o.skeleton.bones[si.getComponent(i, j)].name)] ?? 0);
    const mesh = new THREE.SkinnedMesh(geo, o.material); mesh.frustumCulled = false; bodyMesh.parent.add(mesh); mesh.position.copy(bodyMesh.position); mesh.quaternion.copy(bodyMesh.quaternion); mesh.bind(bodyMesh.skeleton, bodyMesh.bindMatrix);
    parts.push({ mesh, base, normals });
  });
  if (!parts.length) throw new Error(`${fitted.title} came back without a mesh.`);
  return { ...fitted, parts, center: new THREE.Box3().setFromPoints(parts.flatMap(p => p.base)).getCenter(new THREE.Vector3()) };
}
function applyFit(item, fit) {
  const f = fitOf(item.part, fit), off = new THREE.Vector3(...f.offset).applyMatrix4(C), c = item.center;
  const about = m => C.clone().multiply(m).multiply(Cinv);
  const M = new THREE.Matrix4().makeTranslation(c.x + off.x, c.y + off.y, c.z + off.z)
    .multiply(about(new THREE.Matrix4().makeRotationFromEuler(new THREE.Euler(...f.rotate.map(THREE.MathUtils.degToRad), 'ZYX'))))
    .multiply(about(new THREE.Matrix4().makeScale(f.scale, f.scale * f.depth_scale, f.scale))).multiply(new THREE.Matrix4().makeTranslation(-c.x, -c.y, -c.z));
  const N = new THREE.Matrix3().getNormalMatrix(M), local = bodyMesh.bindMatrix.clone().invert().multiply(M), v = new THREE.Vector3();
  for (const p of item.parts) {
    const pos = p.mesh.geometry.attributes.position, nrm = p.mesh.geometry.attributes.normal;
    p.base.forEach((b, i) => { v.copy(b).applyMatrix4(local); pos.setXYZ(i, v.x, v.y, v.z); v.copy(p.normals[i]).applyMatrix3(N).normalize(); nrm.setXYZ(i, v.x, v.y, v.z); });
    pos.needsUpdate = nrm.needsUpdate = true;
  }
}
function pose() {
  const act = state.manifest.actions.find(a => a.id === state.action), clip = clips[act.name]; mixer.stopAllAction();
  if (clip) { const a = mixer.clipAction(clip); a.play(); a.paused = true; a.time = Math.min(clip.duration, Math.min(...clip.tracks.map(t => t.times[0])) + state.frame * state.manifest.frame_step / state.manifest.fps); mixer.update(0); }
  figure.rotation.y = -(state.facing <= 4 ? state.facing : 8 - state.facing) * Math.PI / 4; view.scene.updateMatrixWorld(true);
}
// The client draws the body, then each item over it, cut only by the body parts in front of it. Same here: every item gets
// a fresh depth buffer that holds just the body.
function draw(camera) {
  const r = view.renderer, meshes = [...state.worn.values()].flatMap(i => i.parts.map(p => p.mesh)), show = on => meshes.forEach(m => m.visible = on);
  show(false); bodyMesh.visible = true; bodyMesh.material = skinMaterial; r.clear(); r.render(view.scene, camera);
  for (const slot of stackOrder([...state.worn.keys()], state.order, state.facing)) {
    r.clearDepth(); bodyMesh.visible = true; bodyMesh.material = DEPTH; r.render(view.scene, camera);
    bodyMesh.visible = false; const own = state.worn.get(slot).parts.map(p => p.mesh); own.forEach(m => m.visible = true); r.render(view.scene, camera); own.forEach(m => m.visible = false);
  }
  bodyMesh.visible = true; bodyMesh.material = skinMaterial; show(true);
}
function drawGame() {
  const r = view.renderer; r.setRenderTarget(target); draw(view.game); r.readRenderTargetPixels(target, 0, 0, ...GAME, pixels); r.setRenderTarget(null);
  const c = $('sprite'), [w, h] = GAME; if (c.width !== w) { c.width = w; c.height = h; }
  const ctx = c.getContext('2d'), image = ctx.createImageData(w, h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const from = ((h - 1 - y) * w + (state.facing > 4 ? w - 1 - x : x)) * 4, to = (y * w + x) * 4;
    if (pixels[from + 3] > 127) { for (let k = 0; k < 3; k++) image.data[to + k] = pixels[from + k] & 0xf8; image.data[to + 3] = 255; }
  }
  ctx.putImageData(image, 0, 0);
}
let last = 0;
function loop(now) {
  requestAnimationFrame(loop); if (!bodyMesh || document.hidden) return;
  const count = state.manifest.actions.find(a => a.id === state.action).frames;
  if (state.playing && now - last > 80) { last = now; if (count > 1) { state.frame = (state.frame + 1) % count; $('frame').value = state.frame; frameText(); } }
  pose(); $('view').style.transform = state.facing > 4 ? 'scaleX(-1)' : '';
  if (state.mode === 'game') drawGame(); else { controls.update(); draw(view.cam); }
}
function frameText() { $('frameText').textContent = `${state.frame + 1} / ${+$('frame').max + 1}`; }
function setAction(id) { state.action = +id; state.frame = 0; $('action').value = id; $('frame').max = state.manifest.actions.find(a => a.id === state.action).frames - 1; $('frame').value = 0; frameText(); }
function setPlaying(on) { state.playing = on; $('play').textContent = on ? 'Pause' : 'Play'; }

// ---------- library ----------
const all = () => [...state.starters, ...state.items.values()];
function filtered() { return all().filter(e => matches(e, { text: $('search').value, kind: $('kind').value, slot: $('slotFilter').value, sex: $('sexFilter').value })); }
const watcher = new IntersectionObserver(found => { for (const f of found) if (f.isIntersecting) { watcher.unobserve(f.target); queueThumb(f.target); } }, { root: $('grid'), rootMargin: '200px' });
let shownKey = '';
function drawGrid(force = false) {
  const list = filtered(), key = list.map(e => e.id).join(); if (!force && key === shownKey) return; shownKey = key;
  const grid = $('grid'), top = grid.scrollTop, cards = new Map([...grid.children].map(c => [c.dataset.id, c]));
  grid.replaceChildren(...list.map(e => cards.get(e.id) || card(e))); grid.scrollTop = top; markCards();
  $('count').textContent = list.length ? `${list.length} ${list.length === 1 ? 'model' : 'models'}` : all().length ? 'Nothing matches. Clear the search or choose another kind.' : '';
}
function card(e) {
  const c = document.createElement('div'); c.className = 'card'; c.dataset.id = e.id; c.setAttribute('role', 'option'); c.title = e.file;
  const pic = document.createElement('div'); pic.className = 'pic'; pic.textContent = e.kind === 'motion' ? `Motion, ${(e.seconds || 0).toFixed(1)} s` : e.kind === 'damaged' || e.kind === 'empty' ? 'Cannot be shown' : '';
  const cut = document.createElement('span'); cut.className = 'cut'; cut.textContent = [e.source === 'starter' ? 'Starter' : e.sex, e.slot].filter(Boolean).join(', ') || e.kind;
  c.append(pic, e.title, cut); c.onclick = guard(() => select(e.id)); c.ondblclick = guard(() => e.equip && e.slot && equip(e, e.slot));
  if (!pic.textContent) watcher.observe(c); return c;
}
function markCards() {
  const worn = new Set(doc.worn.map(w => w.source + w.file));
  for (const c of $('grid').children) { const e = find(c.dataset.id); c.setAttribute('aria-selected', c.dataset.id === state.selected); c.classList.toggle('worn', worn.has((e.source || 'granny') + e.file)); }
}
const find = id => state.items.get(id) || state.starters.find(s => s.id === id);

// One small renderer draws thumbnails; the server keeps them, so each model is drawn once.
const small = { renderer: new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true }), scene: new THREE.Scene(), cam: new THREE.PerspectiveCamera(26, 1, .01, 50) };
small.renderer.setSize(192, 192, false);
const big = { renderer: null, scene: new THREE.Scene(), cam: new THREE.PerspectiveCamera(26, 1, .01, 50), mixer: null, model: null };
for (const s of [small.scene, big.scene]) { s.add(new THREE.HemisphereLight(0xffffff, 0x445064, 2.2)); const l = new THREE.DirectionalLight(0xffffff, 1.6); l.position.set(-1, 2, 2); s.add(l); }
function frameModel(model, cam) {
  model.updateMatrixWorld(true); const box = new THREE.Box3(), v = new THREE.Vector3();
  model.traverse(o => { if (o.isMesh) { const p = o.geometry.attributes.position; for (let i = 0; i < p.count; i++) box.expandByPoint(o.isSkinnedMesh ? o.applyBoneTransform(i, v.fromBufferAttribute(p, i)) : v.fromBufferAttribute(p, i).applyMatrix4(o.matrixWorld)); } });
  const centre = box.getCenter(new THREE.Vector3()), radius = Math.max(box.getSize(new THREE.Vector3()).length() / 2, .02);
  cam.position.copy(centre).add(new THREE.Vector3(-.45, .28, 1).normalize().multiplyScalar(radius / Math.sin(13 * Math.PI / 180))); cam.near = radius / 50; cam.far = radius * 20; cam.lookAt(centre); cam.updateProjectionMatrix(); return centre;
}
function dispose(model) { model?.traverse(o => { if (o.isMesh) { o.geometry.dispose(); o.material.map?.dispose(); o.material.dispose(); } }); }
const queue = []; let drawing = false; const haveThumb = new Set();
async function queueThumb(c) {
  queue.push(c); if (drawing) return; drawing = true;
  while (queue.length) {
    const next = queue.pop(), id = next.dataset.id, pic = next.querySelector('.pic'); if (!next.isConnected) { watcher.observe(next); continue; }
    try {
      let url = `/media/thumb/${id}.png`;
      if (!haveThumb.has(id)) {
        const g = await loader.loadAsync(`/media/model/${id}.glb`); small.scene.add(g.scene); frameModel(g.scene, small.cam); small.renderer.render(small.scene, small.cam); small.scene.remove(g.scene); dispose(g.scene);
        const blob = await new Promise(r => small.renderer.domElement.toBlob(r)); url = URL.createObjectURL(blob);
        fetch('/api/thumb/' + id, { method: 'POST', body: blob }).then(() => haveThumb.add(id)).catch(() => {});
      }
      const img = new Image(); img.alt = ''; img.src = url; pic.replaceChildren(img);
    } catch { pic.textContent = 'Cannot be shown'; }
  }
  drawing = false;
}

let bigControls, bigTicket = 0;
async function select(id) {
  state.selected = id; markCards(); const e = find(id), ticket = ++bigTicket; $('inspect').hidden = false;
  $('itemTitle').textContent = e.title; $('itemMeta').textContent = [e.source === 'starter' ? 'Bundled CC0 starter' : e.file, e.points ? `${e.points} points` : '', e.kind === 'motion' && e.actions.length ? `UO action ${e.actions.join(', ')}` : '', e.body_id ? `client body ${e.body_id}` : ''].filter(Boolean).join(' · ');
  $('itemNotes').replaceChildren(...e.notes.map(n => Object.assign(document.createElement('li'), { textContent: n })));
  $('equipRow').hidden = !e.equip; $('slotPick').hidden = !!e.slot; if (e.equip) $('equip').textContent = doc.worn.some(w => w.slot === e.slot) ? `Replace ${e.slot}` : 'Equip';
  if (e.kind === 'body' && !e.notes.length) $('itemNotes').append(Object.assign(document.createElement('li'), { textContent: 'For viewing and for playing motions. Items are fitted to the UO body in the middle, because that is the body the client draws.' }));
  $('big').hidden = e.kind === 'damaged' || e.kind === 'empty'; if ($('big').hidden) return;
  if (!big.renderer) { big.renderer = new THREE.WebGLRenderer({ canvas: $('big'), antialias: true, alpha: true }); big.renderer.setPixelRatio(Math.min(devicePixelRatio, 2)); bigControls = new OrbitControls(big.cam, $('big')); bigControls.enablePan = false; bigControls.autoRotate = !matchMedia('(prefers-reduced-motion: reduce)').matches; bigControls.autoRotateSpeed = 1.5; requestAnimationFrame(bigLoop); }
  const g = await loader.loadAsync(`/media/model/${id}.glb`); if (ticket !== bigTicket) { dispose(g.scene); return; }
  if (big.model) { big.scene.remove(big.model); dispose(big.model); }
  big.model = g.scene; big.scene.add(big.model); big.model.traverse(o => o.frustumCulled = false); big.mixer = g.animations.length ? new THREE.AnimationMixer(big.model) : null; big.mixer?.clipAction(g.animations[0]).play(); big.mixer?.update(0);
  bigControls.target.copy(frameModel(big.model, big.cam));
}
const clock = new THREE.Clock();
function bigLoop() {
  requestAnimationFrame(bigLoop); if (document.hidden || $('inspect').hidden) return;
  const w = $('big').clientWidth; if (w && big.renderer.getSize(new THREE.Vector2()).x !== w) big.renderer.setSize(w, w, false);
  big.mixer?.update(clock.getDelta()); bigControls.update(); big.renderer.render(big.scene, big.cam);
}

async function follow() {                           // read the library while it is being indexed
  for (;;) {
    const s = await api(`/api/library?since=${state.items.size}`);
    if (s.run !== state.run) { state.run = s.run; if (state.items.size) { state.items.clear(); continue; } }
    for (const e of s.items) state.items.set(e.id, e);
    $('folderText').textContent = s.error || (s.folder ? s.done < s.total ? `Reading ${s.done} of ${s.total} models…` : `${s.total} models in ${s.folder}` : 'Showing the bundled starter items. Choose the Models folder of a 3D client to browse its models.');
    $('scan').hidden = !s.total || s.done >= s.total; $('scan').firstElementChild.style.width = `${100 * s.done / Math.max(s.total, 1)}%`;
    drawGrid(); if (s.error || s.done >= s.total) return s;
    await pause(250);
  }
}
async function openFolder(folder) { if (!folder) return; await api('/api/library/open', { folder }); state.items.clear(); state.run = -1; await follow(); await restore(); }

// ---------- the outfit ----------
const wornIn = slot => doc.worn.find(w => w.slot === slot);
function changed(label) { history.commit(doc, label); refresh(); }
function refresh() {
  $('outfitName').value = doc.name; const dirty = !same(doc, savedDoc); $('saved').textContent = dirty ? 'Unsaved changes' : doc.worn.length ? 'Saved' : 'Nothing to save yet'; $('saved').dataset.state = dirty ? 'dirty' : doc.worn.length ? 'saved' : '';
  $('undo').disabled = !history.canUndo; $('redo').disabled = !history.canRedo; $('export').disabled = !doc.worn.length; $('wornEmpty').hidden = !!doc.worn.length;
  const order = stackOrder(doc.worn.map(w => w.slot), state.order, state.facing).reverse();
  $('worn').replaceChildren(...order.map(slot => {
    const w = wornIn(slot), li = document.createElement('li'), pick = document.createElement('button'), off = document.createElement('button'), small = document.createElement('small');
    li.className = (slot === state.slot ? 'on ' : '') + (state.worn.has(slot) ? '' : 'missing'); small.textContent = state.worn.has(slot) ? slot : state.waiting?.has(slot) ? `${slot}, fitting…` : `${slot}, model not found`;
    pick.append(w.title, small); pick.onclick = () => { state.slot = state.slot === slot ? null : slot; refresh(); };
    off.textContent = 'Remove'; off.className = 'quiet'; off.setAttribute('aria-label', `Remove ${w.title}`); off.onclick = guard(() => remove(slot)); li.append(pick, off); return li;
  }));
  fitPanel(); markCards(); const e = state.selected && find(state.selected); if (e?.equip && e.slot) $('equip').textContent = wornIn(e.slot) ? `Replace ${e.slot}` : 'Equip';
}
async function equip(entry, slot) {
  if (!slot) throw new Error('Choose a slot for this item first.');
  const button = $('equip'); button.disabled = true; $('stageNote').textContent = `Fitting ${entry.title}…`;
  try {
    const request = { source: entry.source || 'granny', file: entry.file, slot, title: entry.title, dye: null }, fitted = await wear(await finished(await api('/api/equip', request)));
    const out = conflicts(fitted, [...state.worn.values()]);
    for (const s of [slot, ...out]) drop(s);
    state.worn.set(slot, fitted); applyFit(fitted, {});
    doc.worn = [...doc.worn.filter(w => w.slot !== slot && !out.includes(w.slot)), { slot, source: request.source, file: entry.file, title: entry.title, held: entry.held || null, fit: {} }];
    state.slot = slot; changed(`Equip ${entry.title}`); toast(out.length ? `${entry.title} equipped. It needs both hands, so ${out.join(' and ')} came off.` : `${entry.title} equipped.`);
  } finally { button.disabled = false; $('stageNote').textContent = ''; }
}
function drop(slot) { const i = state.worn.get(slot); if (!i) return; for (const p of i.parts) { p.mesh.removeFromParent(); p.mesh.geometry.dispose(); } state.worn.delete(slot); }
function remove(slot) { const w = wornIn(slot); drop(slot); doc.worn = doc.worn.filter(x => x.slot !== slot); if (state.slot === slot) state.slot = null; changed(`Remove ${w.title}`); }
const looks = w => JSON.stringify([w.source, w.file, w.dye || null]);
// Make the character match the document: used by undo, open and after a folder is chosen.
let restoring = 0;
async function restore() {
  const ticket = ++restoring, failed = [];
  for (const slot of [...state.worn.keys()]) { const w = wornIn(slot); if (!w || state.worn.get(slot).looks !== looks(w)) drop(slot); else applyFit(state.worn.get(slot), w.fit || {}); }
  state.waiting = new Set(doc.worn.map(w => w.slot).filter(s => !state.worn.has(s))); refresh();
  for (const w of [...doc.worn]) {
    if (state.worn.has(w.slot)) continue;
    try {
      const fitted = await wear(await finished(await api('/api/equip', w))); if (ticket !== restoring) { fitted.parts.forEach(p => p.mesh.removeFromParent()); return; }
      fitted.looks = looks(w); drop(w.slot); state.worn.set(w.slot, fitted); applyFit(fitted, w.fit || {});
    } catch (e) { failed.push(e.message); }
    state.waiting.delete(w.slot); refresh();
  }
  state.waiting = null; refresh(); if (failed.length) toast(failed[0], true);
}
const SLIDERS = [['Left / right', 'offset', 0, -15, 15, .5, 'cm', 100], ['Front / back', 'offset', 1, -15, 15, .5, 'cm', 100], ['Up / down', 'offset', 2, -15, 15, .5, 'cm', 100], ['Size', 'scale', null, 70, 140, 1, '%', 100], ['Depth', 'depth_scale', null, 60, 180, 1, '%', 100],
  ['Tilt', 'rotate', 0, -45, 45, 1, '°', 1], ['Roll', 'rotate', 1, -45, 45, 1, '°', 1], ['Turn', 'rotate', 2, -45, 45, 1, '°', 1]];
let fitKey = '';
function fitPanel() {
  const item = state.slot && state.worn.get(state.slot), w = state.slot && wornIn(state.slot); $('fitPanel').hidden = !(item && w); if (!item || !w) { fitKey = ''; return; }
  const key = state.slot + item.id + JSON.stringify(w.fit); if (key === fitKey) return; fitKey = key;
  $('fitTitle').textContent = `Fit of ${w.title}`; $('dye').value = w.dye || '#ffffff'; $('dye').disabled = $('undye').disabled = w.source !== 'granny';
  const f = fitOf(item.part, w.fit);
  $('fit').replaceChildren(...SLIDERS.map(([label, field, axis, min, max, step, unit, times]) => {
    const row = document.createElement('label'), input = document.createElement('input'), out = document.createElement('output'); row.className = 'slider';
    Object.assign(input, { type: 'range', min, max, step, value: (axis === null ? f[field] : f[field][axis]) * times }); const text = () => out.textContent = `${+input.value} ${unit}`; text();
    input.oninput = () => { text(); const now = fitOf(item.part, w.fit); w.fit = { ...w.fit, [field]: axis === null ? input.value / times : now[field].map((v, i) => i === axis ? input.value / times : v) }; applyFit(item, w.fit); };
    input.onchange = () => { fitKey = state.slot + item.id + JSON.stringify(w.fit); changed(`${label} of ${w.title}`); }; row.append(label, input, out); return row;
  }));
}
async function dye(colour) { const w = wornIn(state.slot); if (!w) return; if (colour) w.dye = colour; else delete w.dye; changed(`Dye ${w.title}`); await restore(); }
async function step(by) { doc = history.go(history.index + by); skinMaterial.color.set(doc.skin); if (!wornIn(state.slot)) state.slot = null; await restore(); }

// ---------- saving, opening, exporting ----------
async function listOutfits(outfits) { outfits ??= await api('/api/outfits'); $('openOutfit').replaceChildren(new Option(outfits.length ? 'Open outfit…' : 'No saved outfits', ''), ...outfits.map(o => new Option(`${o.name} (${o.items})`, o.key))); $('openOutfit').disabled = !outfits.length; }
async function save() {
  if (!doc.worn.length) throw new Error('Equip something first.');
  let replace = savedDoc.name === doc.name && savedDoc.worn.length > 0;
  try { await api('/api/outfit', { outfit: doc, replace }); }
  catch (e) { if (e.status !== 409) throw e; await api('/api/outfit', { outfit: doc, replace: true }); toast('Replaced the earlier outfit with this name; its old version is kept.'); }
  savedDoc = clone(doc); await listOutfits(); refresh();
}
async function open(key) {
  if (!key) return; $('openOutfit').value = '';
  if (doc.worn.length && !same(doc, savedDoc)) toast('Your unsaved outfit is one Undo away.');
  const next = await api('/api/outfit/' + encodeURIComponent(key)); doc = next; savedDoc = clone(next); state.slot = null; skinMaterial.color.set(doc.skin); history.commit(doc, `Open ${doc.name}`); await restore();
}
async function exportOutfit() {
  const cover = document.querySelector('input[name=cover]:checked').value, actions = cover === 'full' ? 'full' : cover === 'core' ? CORE : [state.action], button = $('export'); button.disabled = true; button.textContent = 'Exporting…';
  try {
    const r = await finished(await api('/api/export', { outfit: doc, actions }), j => $('stageNote').textContent = j.text);
    const box = $('results'), title = document.createElement('h2'), row = document.createElement('div'), shut = document.createElement('button'), folder = document.createElement('button'), table = document.createElement('table'); title.textContent = `${doc.name}: exported`;
    folder.textContent = 'Open folder'; folder.onclick = guard(() => api('/api/reveal', { name: r.actions[0].gif.split('/')[3] })); shut.textContent = 'Close'; shut.className = 'quiet'; shut.onclick = () => box.hidden = true; row.className = 'row'; row.append(title, folder, shut);
    table.innerHTML = '<tr><th>Slot</th><th>Item</th><th>Frames</th><th>Cut off</th><th>Empty</th><th>Game file matches</th></tr>';
    for (const i of r.items) { const tr = table.insertRow(); for (const t of [i.slot, i.title, i.frames, i.clipped_frames, i.empty_frames, i.vd_alpha_and_anchor_roundtrip ? 'yes' : 'NO']) tr.insertCell().textContent = t; }
    box.replaceChildren(row, ...r.actions.map(a => Object.assign(new Image(), { src: a.gif + '?' + Date.now(), alt: `Action ${a.action}, five stored directions` })), table); box.hidden = false; toast(`Exported to ${r.folder}`);
  } finally { button.disabled = false; button.textContent = 'Export sprites'; $('stageNote').textContent = ''; }
}

// ---------- wiring ----------
for (const [i, [name, where]] of FACINGS.entries()) { const b = document.createElement('button'); b.textContent = name; b.title = `Faces ${where}${i > 4 ? ' (mirrored by the client)' : ''}`; b.setAttribute('aria-pressed', i === state.facing); b.onclick = () => { state.facing = i; for (const x of $('facings').children) x.setAttribute('aria-pressed', x === b); refresh(); }; $('facings').append(b); }
for (const b of document.querySelectorAll('.modes button')) b.onclick = () => { state.mode = b.dataset.mode; for (const x of b.parentElement.children) x.setAttribute('aria-pressed', x === b); $('view').hidden = state.mode === 'game'; $('sprite').hidden = state.mode !== 'game'; };
for (const id of ['search', 'kind', 'slotFilter', 'sexFilter']) $(id).oninput = () => drawGrid();
$('grid').onkeydown = e => { const cards = [...$('grid').children], at = cards.findIndex(c => c.dataset.id === state.selected), columns = getComputedStyle($('grid')).gridTemplateColumns.split(' ').length, move = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: columns, ArrowUp: -columns }[e.key]; if (move) { e.preventDefault(); const c = cards[Math.max(0, Math.min(cards.length - 1, at + move))]; c?.scrollIntoView({ block: 'nearest' }); if (c) guard(select)(c.dataset.id); } else if (e.key === 'Enter' && at >= 0) $('equip').click(); };
$('paste').onclick = () => { const row = $('pathRow'); row.hidden = !row.hidden; $('paste').setAttribute('aria-expanded', !row.hidden); if (!row.hidden) $('folder').focus(); };
$('pathRow').onsubmit = guard(async e => { e.preventDefault(); await openFolder($('folder').value.trim().replace(/^"|"$/g, '')); $('pathRow').hidden = true; });
$('pick').onclick = guard(async () => openFolder((await api('/api/library/pick', { pick: true })).folder));
$('equip').onclick = guard(async () => { const e = find(state.selected); await equip(e, e.slot || $('equipSlot').value); });
$('play').onclick = () => setPlaying(!state.playing); $('action').onchange = e => setAction(e.target.value); $('frame').oninput = e => { setPlaying(false); state.frame = +e.target.value; frameText(); };
$('undo').onclick = guard(() => step(-1)); $('redo').onclick = guard(() => step(1)); $('save').onclick = guard(save); $('openOutfit').onchange = guard(e => open(e.target.value));
$('outfitName').onchange = e => { doc.name = e.target.value.trim() || 'New outfit'; changed('Rename'); };
$('dye').onchange = guard(e => dye(e.target.value)); $('undye').onclick = guard(() => dye(null)); $('resetFit').onclick = () => { const w = wornIn(state.slot); w.fit = {}; applyFit(state.worn.get(state.slot), {}); changed(`Reset ${w.title}`); };
$('export').onclick = () => $('exportDialog').showModal(); $('exportDialog').onclose = guard(async () => { if ($('exportDialog').returnValue === 'go') await exportOutfit(); $('exportDialog').returnValue = ''; });
addEventListener('keydown', e => { if (!(e.ctrlKey || e.metaKey) || e.target.matches('input[type=text],input[type=search]')) return; const k = e.key.toLowerCase(); if (k === 'z' && !e.shiftKey) { e.preventDefault(); $('undo').click(); } else if (k === 'y' || (k === 'z' && e.shiftKey)) { e.preventDefault(); $('redo').click(); } else if (k === 's') { e.preventDefault(); $('save').click(); } });
addEventListener('beforeunload', e => { if (doc.worn.length && !same(doc, savedDoc)) e.preventDefault(); });

guard(async () => {
  const s = await api('/api/state'); Object.assign(state, { layers: s.layers, order: s.draw_order, starters: s.starters }); for (const id of s.thumbs) haveThumb.add(id);
  for (const l of s.layers.filter(l => l.animated)) { $('slotFilter').add(new Option(l.name, l.name)); $('equipSlot').add(new Option(l.name, l.name)); } $('equipSlot').value = 'InnerTorso';
  await listOutfits(s.outfits); drawGrid(); refresh(); requestAnimationFrame(loop);
  await Promise.all([loadPlayer(s.player), follow()]); document.body.dataset.ready = 'true';
})();
