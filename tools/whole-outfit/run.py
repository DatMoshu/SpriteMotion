"""Build a whole outfit from a Fit Lab catalogue, composite it as the client draws it, and export review media.

    python tools/whole-outfit/run.py add       --pack DIR --id cap --slot Helm --file cap.glb [--held weapon1h]
    python tools/whole-outfit/run.py preview   --catalog lab-items.json --out sheet.png [--close head] [--poses rest,0:3,9:3] ITEM_ID...
    python tools/whole-outfit/run.py build     --catalog lab-items.json --work DIR [--adjustments lab-adjustments.json]
                                               [--actions 0,4,9 | full] [--parallel 4] [--force] ITEM_ID...
    python tools/whole-outfit/run.py body      --work DIR [--actions ...]
    python tools/whole-outfit/run.py composite --catalog lab-items.json --work DIR --out DIR [--items a,b,...]
                                               [--skin '#c68e66' | none] [--direction 2] [--story ID]
    python tools/whole-outfit/run.py export    --catalog lab-items.json --work DIR --out DIR --name walk-outfit
                                               --action 0 [--items a,b,...] [--skin ...] [--scale 4] [--directions 0,1,2,3,4]

`add` registers a model made directly on the UO rest pose (metres, Z up, facing -Y) as an item of your own pack: it writes
DIR/outfit-mapping.json and DIR/lab-items.json. `preview` shows items on the posed body with real depth in seconds and
warns about wrong units or position, so fits are settled before any sprite is built.

`--catalog` also takes a pack folder, or `cc0-starter` for the bundled pack without a Fit Lab export. `build` makes one job per item and
records it in DIR/jobs.json; items whose inputs, fit and renderer are unchanged are skipped, and --parallel runs several
at once, each in its own content store under DIR. `body` renders the bare body into DIR/body. `composite` stacks the
frames in the client's draw order for each facing (games/ultima-online/equipment/layers.json `draw_order`), checks every
frame and writes contact sheets, an overview, two GIFs and a per-slot table named
spritemotion_<story>_<subject>_<kind>_<YYYYMMDD-HHMM>.<ext>. `export` writes one action as lossless frames in client
colours, a contact sheet, a GIF and a lossless APNG, enlarged by whole pixels only. Work and output folders must be
outside the checkout; output from a licensed or game-derived pack stays private.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tools/uo-content'))
ACTIONS = (0, 4, 9, 17, 22, 25)
FACINGS = ('SE', 'S', 'SW', 'W', 'NW')      # stored directions 0-4; the client mirrors 3, 2, 1 for N, NE, E
FRAME_MS = 80                                # the classic client's character animation delay
LOOPING = {0, 1, 2, 3, 4, 15, 23, 24, 25}    # walks, runs and stands repeat; other actions play once and hold
SKIN = '#d9a27a'
# Pack slot names, back to front, for parts that share one UO layer (a modular pack's knees and boots).
ORDER = ['back', 'boots', 'knees', 'legs', 'hips', 'chest', 'upper-arms', 'forearms', 'elbows', 'shoulders', 'gloves',
         'hip-back', 'hip-front', 'hip-sides', 'face', 'hair', 'helm']
LAYERS = json.loads((ROOT/'games/ultima-online/equipment/layers.json').read_text(encoding='utf-8'))


def uo_order(facing=None):
    """The client's back-to-front layer names for a facing (`SE`, or a stored direction 0-4)."""
    if isinstance(facing, int): facing = FACINGS[facing]
    order = LAYERS['draw_order']
    return order.get('facings', {}).get(facing, order['default'])


def draw_rank(slot, facing=None):
    """Back-to-front position of a slot for one facing, for pack slot names and UO layer names alike."""
    order = uo_order(facing)
    if slot in order: return order.index(slot)
    if slot in ORDER:
        # Modular packs: 'back' moves with the cloak; the rest keep the pack's own order.
        return order.index('Cloak') - .5 if slot == 'back' and facing is not None and order[0] != 'Cloak' else ORDER.index(slot)
    raise ValueError(f'Unknown slot {slot!r}: add it to ORDER or to draw_order in games/ultima-online/equipment/layers.json')


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def load_catalog(value):
    """A Fit Lab lab-items.json with absolute paths, or the bundled starter pack by name."""
    if value == 'cc0-starter':
        import starters
        items = [{'id': i['id'], 'slot': i['name'].split(' — ')[0], 'part': i['id'], 'files': [str(starters.ASSETS/i['asset'])]}
                 for i in starters.catalog() if i['kind'] == 'animated' and i.get('mapping')]
        return {'mapping': str(starters.ASSETS/'outfit-mapping.json'), 'items': items}
    sys.path.insert(0, str(ROOT/'tools/fit-lab'))
    import labpaths
    path = Path(value)
    return labpaths.load(path/'lab-items.json' if path.is_dir() else path)


# Slot -> PART of the UO model's binder, where the layer's studio part is not specific enough.
BIND_PART = {'Hair': 'hair', 'FacialHair': 'beard', 'Neck': 'neck', 'Waist': 'belt', 'MiddleTorso': 'robe'}
HELD = {'OneHanded': ('weapon1h',), 'TwoHanded': ('shield', 'polearm', 'axe2h', 'bow')}


def new_part(item_id, slot, held=None):
    """Mapping entry for an item modelled on the UO rest pose."""
    layer = next((l for l in LAYERS['layers'] if l['name'] == slot), None)
    if layer is None or not layer['animated']:
        raise ValueError(f'{slot!r} is not an animated slot. Choose one of: {", ".join(l["name"] for l in LAYERS["layers"] if l["animated"])}')
    part = {'code': item_id, 'name': slot, 'status': 'uo', 'uo_layer': layer['id'], 'studio_part': layer.get('studio_part', 'quiver'),
            'space': 'target', 'bind': 'canonical', 'hide_body': {'enabled': True, 'outward': .02, 'inward': .01}}
    if slot in HELD:
        held = held or HELD[slot][0]
        if held not in HELD[slot]: raise ValueError(f'--held for {slot} must be one of: {", ".join(HELD[slot])}')
        part.update(studio_part=held, place='canonical')
    elif held: raise ValueError('--held is only for OneHanded and TwoHanded items.')
    elif slot in BIND_PART: part['bind_part'] = BIND_PART[slot]
    if slot in ('Shirt', 'Pants', 'Shoes', 'Gloves', 'InnerTorso', 'InnerLegs', 'Arms'): part['surface_clearance'] = .012
    return part


def add(args):
    import re
    pack, model = Path(args.pack).resolve(), Path(args.file).resolve()
    if not re.fullmatch('[a-z0-9][a-z0-9-]*', args.id): raise SystemExit('--id uses lower-case letters, digits and dashes.')
    if model.suffix.lower() not in ('.glb', '.gltf', '.fbx') or not model.is_file(): raise SystemExit(f'{model} is not a GLB, glTF or FBX file.')
    try: part = new_part(args.id, args.slot, args.held)
    except ValueError as error: raise SystemExit(str(error)) from None
    pack.mkdir(parents=True, exist_ok=True); mapping, catalog = pack/'outfit-mapping.json', pack/'lab-items.json'
    name = re.sub('[^a-z0-9-]+', '-', pack.name.lower()).strip('-') or 'my-items'
    document = read_json(mapping) if mapping.exists() else {
        'schema': 'spritemotion.asset-pack', 'schema_version': 1, 'id': name, 'title': pack.name, 'game': 'ultima-online',
        'target_rig': 'uo-model3d-v13', 'source': {'env': 'SPRITEMOTION_OWN_ITEMS'}, 'bones': {}, 'parts': []}
    listing = read_json(catalog) if catalog.exists() else {'pack': name, 'mapping': str(mapping), 'items': []}
    old = next((p for p in document['parts'] if p['code'] == args.id), None)
    if old and old['name'] != args.slot: raise SystemExit(f'{args.id} is already a {old["name"]} item in this pack. Use another --id.')
    if not old: document['parts'].append(part)   # adding again points at a new file and keeps tuned fits
    listing['items'] = [i for i in listing['items'] if i['id'] != args.id] + [{'id': args.id, 'slot': args.slot, 'part': args.id, 'family': pack.name, 'files': [str(model)]}]
    for path, value in ((mapping, document), (catalog, listing)): path.write_text(json.dumps(value, indent=2)+'\n', encoding='utf-8')
    print(f'{args.id} ({args.slot}, layer {part["uo_layer"]}) is in {pack}. Next:\n  python tools/whole-outfit/run.py preview --catalog "{pack}" --out {args.id}.png {args.id}')


def placement_warnings(report, layer_bones):
    """Plain-language problems with an item's rest-pose box: wrong units, below the ground, or off the body."""
    low, high = report['low'], report['high']; size = max(h-l for l, h in zip(low, high)); found = []
    if size > 3: found.append(f'{size:.1f} m across: the file is probably in centimetres or millimetres; scale it to metres and apply the scale.')
    elif size < .03: found.append(f'only {size*100:.1f} cm across: check the units; the model must be in metres.')
    elif layer_bones is not None:
        gap = max(max(l-b[1], b[0]-h, 0) for l, h, b in zip(low, high, layer_bones))
        if gap > .1: found.append(f'{gap*100:.0f} cm away from the body: model it in place on the UO rest pose (Z up, facing -Y).')
    if report['vertices'] > 20000: found.append(f'{report["vertices"]} vertices: binding will be slow and the detail is lost at sprite size; decimate to about 10,000.')
    return found


BODY_BOX = ((-.74, .74), (-.25, .14), (-.01, 1.86))   # the UO rest pose, metres


def preview(args):
    import pipeline
    import tempfile
    catalog = load_catalog(args.catalog); known = {i['id']: i for i in catalog['items']}; chosen = args.items or list(known)
    unknown = [i for i in chosen if i not in known]
    if unknown: raise SystemExit(f'Not in the catalogue: {", ".join(unknown)}. It has: {", ".join(known)}')
    poses = [(-1, 0) if p == 'rest' else tuple(int(v) for v in p.split(':')) for p in args.poses.split(',')]
    out = Path(args.out); out = out if out.suffix.lower() == '.png' else out/'fit-preview.png'; out.parent.mkdir(parents=True, exist_ok=True)
    spec = {'backend': str(pipeline.BACKEND), 'mapping': catalog['mapping'], 'items': [known[i] for i in chosen], 'poses': poses, 'size': args.size,
            'close': args.close, 'adjustments': read_json(args.adjustments) if args.adjustments else {'parts': {}, 'items': {}}, 'out': str(out)}
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)/'preview.json'; path.write_text(json.dumps(spec), encoding='utf-8')
        done = subprocess.run([pipeline.blender_path(), '-b', '--factory-startup', '--python-exit-code', '1', '--python',
                               str(Path(__file__).with_name('fit_preview.py')), '--', str(path)], capture_output=True, text=True)
    if done.returncode: raise SystemExit('Preview failed:\n'+'\n'.join((done.stdout+done.stderr).strip().splitlines()[-6:]))
    measured = Path(str(out)+'.json'); report = read_json(measured); measured.unlink()
    for item_id, box in report.items():
        size = [round((h-l)*100) for l, h in zip(box['low'], box['high'])]
        print(f'{item_id}: {size[0]} x {size[1]} x {size[2]} cm, {box["vertices"]} vertices')
        for warning in placement_warnings(box, BODY_BOX): print(f'  CHECK {warning}')
    print('Preview:', out)


def parse_actions(value):
    if value in (None, ''): return list(ACTIONS)
    if value == 'full': return list(range(35))
    actions = sorted({int(a) for a in str(value).split(',')})
    if not actions or not 0 <= actions[0] <= actions[-1] <= 34: raise ValueError('Actions are IDs from 0 to 34, or "full".')
    return actions


def signature(spec, fingerprint, files):
    """Everything that decides an item's pixels: a build with the same signature need not run again."""
    digest = hashlib.sha256(json.dumps([spec, fingerprint], sort_keys=True).encode())
    for path in files: digest.update(Path(path).read_bytes())
    return digest.hexdigest()


def job_dir(work, record):
    """A job's folder: --parallel stores live under DIR, older records name a job in the content home."""
    if 'path' in record: return Path(work)/record['path']
    import pipeline
    return pipeline.HOME/'jobs'/record['job']


def build(args):
    import pipeline
    catalog = load_catalog(args.catalog)
    adjustments = read_json(args.adjustments) if args.adjustments else {'parts': {}, 'items': {}}
    mapping = read_json(catalog['mapping'])
    work = Path(args.work); work.mkdir(parents=True, exist_ok=True)
    record = work/'jobs.json'
    jobs = read_json(record) if record.exists() else {}
    actions = parse_actions(args.actions)
    fingerprint = [pipeline.render_fingerprint(), pipeline.sha(pipeline.BACKEND/'model/UO_Body_0x190.blend')]
    known = {i['id']: i for i in catalog['items']}
    unknown = [i for i in args.items if i not in known]
    if unknown: raise SystemExit(f'Not in the catalogue: {", ".join(unknown)}. It has: {", ".join(known)}')
    todo = []
    for item_id in args.items or list(known):
        item = known[item_id]
        part = next(p for p in mapping['parts'] if p['code'] == item['part'])
        spec = {'name': item_id, 'part': part['studio_part'], 'mode': 'full' if len(actions) == 35 else 'preview', 'actions': actions,
                'fit': 'preserve', 'source_files': item['files'], 'palette': item.get('palette'), 'pack_mapping': catalog['mapping'],
                'pack_part': item['part'], 'fit_item': {k: item[k] for k in ('id', 'slot', 'part')}, 'fit_adjustments': adjustments}
        key = signature({**spec, 'pack_mapping': part, 'bones': mapping['bones'] if part.get('space') != 'target' else None,
                         'fit_rules': mapping.get('fit')}, fingerprint, [*item['files'], *filter(None, [item.get('palette')])])
        old = jobs.get(item_id, {})
        if not args.force and old.get('signature') == key and (job_dir(work, old)/'validation.json').is_file():
            print(item_id, 'unchanged', flush=True); continue
        todo.append((item_id, spec, key))
    if not todo: return
    workers = max(1, min(args.parallel, len(todo))); lock = threading.Lock(); free = list(range(workers)); failed = []
    threads = str(max(1, (os.cpu_count() or 4)//workers))

    def one(entry):
        item_id, spec, key = entry
        with lock: slot = free.pop()
        try:
            # One content store per worker: a store allows one build at a time and expires old outputs on its own.
            home = work/'content'/str(slot); start = time.time()
            path = work/'specs'/f'{item_id}.json'; path.parent.mkdir(exist_ok=True); path.write_text(json.dumps(spec), encoding='utf-8')
            env = dict(os.environ, SPRITEMOTION_CONTENT_HOME=str(home), SPRITEMOTION_KEEP_OUTPUT_JOBS='1000')
            env.setdefault('SPRITEMOTION_RENDER_THREADS', threads)
            done = subprocess.run([sys.executable, str(ROOT/'tools/uo-content/pipeline.py'), 'build', '--spec', str(path), '--asset', spec['source_files'][0]],
                                  env=env, capture_output=True, text=True, cwd=ROOT,
                                  creationflags=getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0))   # a long batch leaves the desktop usable
            job = (done.stdout.split() or [''])[0]
            with lock:
                if done.returncode:
                    failed.append(item_id); print(f'{item_id} FAILED {job}: {(done.stderr.strip().splitlines() or ["no message"])[-1]}', flush=True); return
                jobs[item_id] = {'job': Path(job).name, 'path': Path(job).relative_to(work).as_posix(), 'sec': round(time.time()-start, 1),
                                 'signature': key, 'actions': actions}
                record.write_text(json.dumps(jobs, indent=1)); print(item_id, jobs[item_id]['job'], jobs[item_id]['sec'], 's', flush=True)
        finally:
            with lock: free.append(slot)
    with ThreadPoolExecutor(workers) as pool: list(pool.map(one, todo))
    if failed: raise SystemExit(f'{len(failed)} of {len(todo)} builds failed: {", ".join(failed)}. The rest are recorded; run the same command to retry.')


def body(args):
    import pipeline
    backend = pipeline.BACKEND
    blend = next((backend/'model').glob('*.blend'))
    out = Path(args.work)/'body'; out.mkdir(parents=True, exist_ok=True)
    command = [pipeline.blender_path(), '--background', '--factory-startup', '--python-exit-code', '1', str(blend), '--python',
               str(Path(__file__).with_name('body_render.py')), '--', str(backend), str(out) + '/', ','.join(map(str, parse_actions(args.actions)))]   # the renderer appends LAYER to OUT_DIR as a string
    with pipeline.storage.Store(Path(args.work)).session() as store:
        result = store.process(command, out)
    if result:
        raise SystemExit(result)


def action_folders(base):
    """{action id: frames folder}, read from the names the renderer writes (NN_action_name)."""
    return {int(p.name.split('_')[0]): p for p in Path(base).iterdir() if p.is_dir()}


def client_colours(image):
    """RGBA as the client stores it: 5 bits per channel and on/off transparency."""
    import numpy as np
    from PIL import Image
    px = np.array(image.convert('RGBA')); five = px[..., :3].astype(np.uint16) >> 3
    px[..., :3] = (five << 3) | (five >> 2); px[..., 3] = np.where(px[..., 3] >= 128, 255, 0); px[px[..., 3] == 0] = 0
    return Image.fromarray(px)


def skin_tone(image, colour):
    """Hue the grey body the way the client does: brightness picks a step on a ramp of one colour. The ramp is our own
    (dark warm shadow, the colour, a pale highlight), not a hue from the game files."""
    import numpy as np
    from PIL import Image
    if not colour or colour == 'none': return image
    if len(colour) != 7 or colour[0] != '#': raise ValueError('--skin must be #RRGGBB or none.')
    mid = np.array([int(colour[i:i+2], 16) for i in (1, 3, 5)], float)
    px = np.array(image.convert('RGBA')); level = px[..., :3].max(-1)/255.
    stops = np.stack([[0, 0, 0], mid*[.42, .3, .3], mid, 255-(255-mid)*.55])
    ramp = np.stack([np.interp(level, [0, .3, .72, 1], stops[:, c]) for c in range(3)], -1)
    px[..., :3] = np.clip(ramp+.5, 0, 255).astype(np.uint8)
    return Image.fromarray(px)


def pieces(mask):
    """Sizes of the 8-connected pieces of a mask, largest first."""
    from scipy import ndimage
    labels, count = ndimage.label(mask, structure=[[1]*3]*3)
    import numpy as np
    return sorted(np.bincount(labels.ravel())[1:].tolist(), reverse=True) if count else []


class Outfit:
    """Frames of the built items over the body, in client order."""
    def __init__(self, args):
        self.work = Path(args.work); jobs = read_json(self.work/'jobs.json'); catalog = load_catalog(args.catalog)
        self.catalog = {i['id']: i for i in catalog['items']}
        self.layer_of = {p['code']: p.get('uo_layer') for p in read_json(catalog['mapping'])['parts']}
        chosen = args.items.split(',') if getattr(args, 'items', None) else list(jobs)
        missing = [i for i in chosen if i not in jobs]
        if missing: raise SystemExit(f'Build these items first: {", ".join(missing)}')
        self.jobs = {i: job_dir(self.work, jobs[i]) for i in chosen}
        self.skin = args.skin; self.body = action_folders(self.work/'body/body/frames')
        self.folders = {i: action_folders(p/'render/clothing/frames') for i, p in self.jobs.items()}
        self.actions = sorted(set(self.body).intersection(*map(set, self.folders.values())))
        self.stats = {i: {'bad': [], 'empty': 0, 'edge': [], 'specks': []} for i in chosen}

    def order(self, direction): return sorted(self.jobs, key=lambda i: draw_rank(self.catalog[i]['slot'], direction))

    def frames(self, action, direction):
        import numpy as np
        from PIL import Image
        base = sorted((self.body[action]/f'dir{direction}').glob('*.png')); out = []
        layers = [(i, sorted((self.folders[i][action]/f'dir{direction}').glob('*.png'))) for i in self.order(direction)]
        for item_id, files in layers:
            if len(files) != len(base): raise SystemExit(f'{item_id}: {len(files)} frames, body has {len(base)} (action {action} dir {direction})')
        for k, path in enumerate(base):
            image = skin_tone(Image.open(path).convert('RGBA'), self.skin)
            for item_id, files in layers:
                layer = Image.open(files[k]); s = self.stats[item_id]
                if layer.size != (256, 256) or layer.mode != 'RGBA': s['bad'].append((action, direction, k, layer.size, layer.mode))
                layer = layer.convert('RGBA'); alpha = layer.getchannel('A'); box = alpha.getbbox()
                if box is None: s['empty'] += 1; continue
                if 0 in box[:2] or 256 in box[2:]: s['edge'].append((action, direction, k)); continue   # clipped: left out
                small = [n for n in pieces(np.asarray(alpha) > 0)[1:] if n < 3]
                if small: s['specks'].append((action, direction, k, len(small)))
                image.alpha_composite(layer)
            out.append(client_colours(image))
        return out


def bounds(images, pad=6):
    box = None
    for image in images:
        b = image.getchannel('A').getbbox()
        if b: box = b if box is None else (min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3]))
    return max(0, box[0]-pad), max(0, box[1]-pad), min(256, box[2]+pad), min(256, box[3]+pad)


def enlarge(image, box, scale, background=None):
    """Crop and enlarge by whole pixels (no smoothing), optionally on a flat background."""
    from PIL import Image
    image = image.crop(box)
    if background: flat = Image.new('RGBA', image.size, background); flat.alpha_composite(image); image = flat
    return image.resize((image.width*scale, image.height*scale), Image.NEAREST)


def save_gif(path, images, durations):
    """One palette for the whole loop and no dithering, so still areas do not shimmer. Returns the largest channel error."""
    import numpy as np
    from PIL import Image
    images = [i.convert('RGB') for i in images]
    strip = Image.new('RGB', (images[0].width, sum(i.height for i in images)))
    y = 0
    for i in images: strip.paste(i, (0, y)); y += i.height
    colours = strip.getcolors(256)
    if colours: palette = Image.new('P', (1, 1)); flat = [v for _, c in colours for v in c]; palette.putpalette(flat+flat[-3:]*(256-len(colours)))
    else: palette = strip.quantize(256, method=Image.Quantize.MAXCOVERAGE, kmeans=3, dither=Image.Dither.NONE)
    indexed = [i.quantize(palette=palette, dither=Image.Dither.NONE) for i in images]
    error = max(int(np.abs(np.asarray(a, np.int16)-np.asarray(b.convert('RGB'), np.int16)).max()) for a, b in zip(images, indexed))
    indexed[0].save(path, save_all=True, append_images=indexed[1:], duration=durations, loop=0, disposal=1, optimize=False)
    return error


def durations(action, count):
    """Client timing; actions that play once hold their last frame so the loop reads."""
    return [FRAME_MS]*count if action in LOOPING else [FRAME_MS]*(count-1)+[FRAME_MS*8]


def composite(args):
    from PIL import Image
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    outfit = Outfit(args); stamp = time.strftime('%Y%m%d-%H%M'); actions = outfit.actions
    comp = {(a, d): outfit.frames(a, d) for a in actions for d in range(5)}
    counts = {a: len(comp[(a, 0)]) for a in actions}
    box = bounds([i for frames in comp.values() for i in frames]); cw, ch = (box[2]-box[0])*2, (box[3]-box[1])*2
    bg = (58, 62, 70, 255)
    label = {a: outfit.body[a].name.split('_', 1)[1] for a in actions}

    def cell(image): return enlarge(image, box, 2, bg)

    def name(subject, kind, ext): return out/f'spritemotion_{args.story}_{subject}_{kind}_{stamp}.{ext}'
    for action in actions:
        sheet = Image.new('RGBA', (counts[action]*cw, 5*ch), bg)
        for d in range(5):
            for k, image in enumerate(comp[(action, d)]): sheet.paste(cell(image), (k*cw, d*ch))
        sheet.convert('RGB').save(name(f'action{action:02d}-{label[action]}', 'contact-sheet', 'png'))
    overview = Image.new('RGBA', (5*cw, len(actions)*ch), bg)
    for r, action in enumerate(actions):
        for d in range(5): overview.paste(cell(comp[(action, d)][0]), (d*cw, r*ch))
    overview.convert('RGB').save(name('all-actions-frame0', 'overview', 'png'))
    for action in [a for a in (0, 17) if a in actions]:
        save_gif(name(f'action{action:02d}-{label[action]}-dir{args.direction}', 'animation', 'gif'),
                 [cell(i) for i in comp[(action, args.direction)]], durations(action, counts[action]))
    rows = ['| slot | item | uo layer | validated | notes |', '|---|---|---|---|---|']
    for i in outfit.order(0):
        validation = read_json(outfit.jobs[i]/'validation.json'); s = outfit.stats[i]
        ok = validation.get('vd_alpha_and_anchor_roundtrip') and not s['bad'] and not validation['clipped_frames']
        rows.append(f"| {outfit.catalog[i]['slot']} | {i} | {outfit.layer_of.get(outfit.catalog[i]['part'])} | {'yes' if ok else 'NO'} | "
                    f"clipped {len(validation['clipped_frames'])}, empty {len(validation['empty_frames'])}, "
                    f"fully-empty {s['empty']}, edge-touching left out {len(s['edge'])}, frames with 1-2 px specks {len(s['specks'])} |")
    name('per-slot', 'table', 'md').write_text('\n'.join(rows)+'\n', encoding='utf-8')
    print('\n'.join(rows))


def export(args):
    """One action as frames/ (native 256x256 client colours), a sheet, a GIF and a lossless APNG, plus export.json."""
    from PIL import Image
    outfit = Outfit(args); action = args.action
    if action not in outfit.actions: raise SystemExit(f'Action {action} is not built for every item and the body. Built: {outfit.actions}')
    directions = [int(d) for d in args.directions.split(',')]; root = Path(args.out)/args.name; root.mkdir(parents=True, exist_ok=True)
    frames = {d: outfit.frames(action, d) for d in directions}; count = len(frames[directions[0]])
    for d in directions:
        folder = root/'frames'/f'dir{d}-{FACINGS[d]}'; folder.mkdir(parents=True, exist_ok=True)
        for k, image in enumerate(frames[d]): image.save(folder/f'{k:02d}.png')
    box = bounds([i for f in frames.values() for i in f]); bg = tuple(int(args.background[i:i+2], 16) for i in (1, 3, 5))+(255,)
    cells = {d: [enlarge(i, box, args.scale, bg) for i in frames[d]] for d in directions}; w, h = cells[directions[0]][0].size
    strips = []
    for k in range(count):
        strip = Image.new('RGBA', (w*len(directions), h), bg)
        for c, d in enumerate(directions): strip.paste(cells[d][k], (c*w, 0))
        strips.append(strip.convert('RGB'))
    timing = durations(action, count); error = save_gif(root/f'{args.name}.gif', strips, timing)
    strips[0].save(root/f'{args.name}.png', save_all=True, append_images=strips[1:], duration=timing, loop=0)
    half = max(1, args.scale//2); sheet = Image.new('RGB', (w//args.scale*half*count, h//args.scale*half*len(directions)), bg[:3])
    for r, d in enumerate(directions):
        for k, image in enumerate(frames[d]): cell = enlarge(image, box, half, bg); sheet.paste(cell.convert('RGB'), (k*cell.width, r*cell.height))
    sheet.save(root/f'{args.name}-sheet.png')
    report = dict(name=args.name, action=action, action_name=outfit.body[action].name.split('_', 1)[1], frames=count, frame_ms=timing,
                  directions=[dict(stored=d, facing=FACINGS[d]) for d in directions], canvas=[256, 256], anchor=[128, 192], crop=list(box),
                  scale=args.scale, skin=args.skin, gif_largest_channel_error=error, items=outfit.order(directions[0]),
                  jobs={i: p.name for i, p in outfit.jobs.items()},
                  checks={i: {k: len(v) if isinstance(v, list) else v for k, v in s.items()} for i, s in outfit.stats.items()})
    (root/'export.json').write_text(json.dumps(report, indent=1), encoding='utf-8'); print(json.dumps(report['checks']), 'gif error', error)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    n = sub.add_parser('add'); n.add_argument('--pack', required=True, help='folder of your own items'); n.add_argument('--id', required=True)
    n.add_argument('--slot', required=True, help='UO layer name, for example Helm or Cloak'); n.add_argument('--file', required=True)
    n.add_argument('--held', help='weapon1h, shield, polearm, axe2h or bow; the model stands upright, grip down')
    v = sub.add_parser('preview'); v.add_argument('--catalog', required=True); v.add_argument('--adjustments'); v.add_argument('--out', required=True)
    v.add_argument('--close', help='bone to zoom on, for example head or hand.R'); v.add_argument('--size', type=int, default=320)
    v.add_argument('--poses', default='rest,0:3,9:3', help='rest or action:frame, comma separated'); v.add_argument('items', nargs='*')
    b = sub.add_parser('build'); b.add_argument('--catalog', required=True); b.add_argument('--adjustments')
    b.add_argument('--work', required=True); b.add_argument('--actions'); b.add_argument('--parallel', type=int, default=1)
    b.add_argument('--force', action='store_true', help='rebuild items whose inputs did not change'); b.add_argument('items', nargs='*')
    y = sub.add_parser('body'); y.add_argument('--work', required=True); y.add_argument('--actions')
    c = sub.add_parser('composite'); c.add_argument('--direction', type=int, default=2)
    c.add_argument('--story', default='whole-outfit', help='story id used in the evidence file names')
    e = sub.add_parser('export'); e.add_argument('--name', required=True); e.add_argument('--action', type=int, required=True)
    e.add_argument('--scale', type=int, default=4); e.add_argument('--directions', default='0,1,2,3,4'); e.add_argument('--background', default='#1e2128')
    for p in (c, e):
        p.add_argument('--catalog', required=True); p.add_argument('--work', required=True); p.add_argument('--out', required=True)
        p.add_argument('--items', help='comma-separated subset of the built items'); p.add_argument('--skin', default=SKIN)
    args = parser.parse_args()
    import pipeline
    pipeline.storage.startup(ROOT, sys.executable)
    if hasattr(args, 'work'): args.work = str(pipeline.storage.paths.external_path(Path(args.work)))
    if hasattr(args, 'out'):
        args.out = str(pipeline.storage.paths.external_path(Path(args.out)))
    {'add': add, 'preview': preview, 'build': build, 'body': body, 'composite': composite, 'export': export}[args.command](args)


if __name__ == '__main__':
    main()
