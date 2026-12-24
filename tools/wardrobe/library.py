"""Index a local folder of Ultima Online 3D client models (.grn): names, slots, textures and motions.

The folder is only ever read. The index is a cache (one JSON file per folder, outside the repository); a file that did
not change since the last scan is not opened again. Scanning runs in the background and results appear as they come.
"""
import hashlib
import json
from pathlib import Path
import re
import threading

from spritemotion import granny

VERSION = 3
CATEGORIES = {'Humans': 'body', 'Animals': 'creature', 'Monsters': 'creature', 'SeaCreatures': 'creature'}

# First match wins. (pattern on the plain name, UO layer name)
WEARABLE = [(p, slot) for p, slot in (
    (r'hair_facial|beard|mustache|gotee', 'FacialHair'), (r'\bhair', 'Hair'), (r'^(ear_ring)', 'Earrings'), (r'^ring_', 'Ring'), (r'^bracelet', 'Bracelet'),
    (r'gorget|necklace', 'Neck'), (r'gloves|gauntlets', 'Gloves'), (r'sleeves', 'Arms'),
    (r'helm|coif|_cap$|^hat_|^mask_|bascinet|kabuto|mempo|hachimaki', 'Helm'), (r'cloak', 'Cloak'), (r'robe|dress|kimono', 'OuterTorso'),
    (r'apron_half', 'Waist'), (r'apron_full|sash|surcoat|shirt_tunic|doublet|shirt_jester', 'MiddleTorso'), (r'kilt|^skirt|haidate', 'OuterLegs'),
    (r'leggings|^pants|kobakama|shorts|skirt_leather', 'Pants'), (r'boots|shoes|sandals|waraji', 'Shoes'),
    (r'breastpiece|bustier|_tunic$|chain_shirt|do-maru|haramaki|^armor_female', 'InnerTorso'), (r'^shirt', 'Shirt'))]
CARRIED = [(p, held) for p, held in (
    (r'^shield', 'shield'), (r'^(light|spell_book)', None), (r'bow', 'bow'),
    (r'staff|spear|halberd|bardiche|naginata|javelin|pitch_fork|crook|fishing|war_fork', 'polearm'),
    (r'axe_2h|double|battle_axe|executioner|maul|sledge|no-dachi|war_hammer|ettin_hammer|troll_axe', 'axe2h'), (r'', 'weapon1h'))]
NOT_ANIMATED = {'Earrings', 'Ring', 'Bracelet'}


def plain_name(stem):
    """'h_male_armor_plate_lod2' -> ('male', 'armor_plate')."""
    name = re.sub(r'_lod\d+$', '', stem.lower()); found = re.match(r'h_(male|female)_?(.*)$', name)
    return (found.group(1), found.group(2)) if found else ('', name)


def title(name):
    return re.sub(r'\s+', ' ', re.sub(r'\barmor\b', '', name.replace('_', ' '))).strip().capitalize() or 'Body'


def wearable_slot(name): return next((slot for pattern, slot in WEARABLE if re.search(pattern, name)), None)
def carried_kind(name): return next(held for pattern, held in CARRIED if re.search(pattern, name))


def tables(root):
    """(model name -> (body id, default colour), motion name -> UO action ids) from the client's own lists, if present."""
    models, motions = {}, {}
    files = {p.name.lower(): p for p in Path(root).iterdir() if p.is_file()}

    def rows(name):
        if name not in files: return
        for line in files[name].read_text(encoding='latin-1').splitlines():
            if line.strip() and not line.startswith('#'): yield [c.strip() for c in line.split('\t')]
    for row in rows('models.txt'):
        if len(row) >= 9 and row[0].isdigit(): models.setdefault(row[8].lower(), (int(row[0]), row[3]))
    for row in rows('human.lst'):
        if len(row) >= 2 and row[0].isdigit(): motions.setdefault(row[1].lower(), []).append(int(row[0]))
    return models, motions


def textures(root):
    """texture name -> file. The larger UT256 version replaces UT128 when both exist."""
    found = {}
    for path in Path(root).rglob('*'):
        if path.suffix.lower() in ('.tga', '.bmp') and path.parent.name.lower() == 'maps': found[path.stem.lower()] = path
    return found


def find_texture(name, available):
    key = name.lower()
    for wanted in (key.replace('ut128_', 'ut256_'), key):
        if wanted in available: return available[wanted]
    return None


def describe(path, root, models, motions, available):
    """One library entry. Never raises: a file that cannot be used says why."""
    relative = path.relative_to(root).as_posix(); sex, name = plain_name(path.stem)
    entry = {'id': hashlib.sha1(relative.lower().encode()).hexdigest()[:12], 'file': relative, 'title': title(name), 'sex': sex, 'slot': None,
             'held': None, 'body_id': None, 'actions': [], 'texture': None, 'notes': [], 'equip': False}
    folder = path.relative_to(root).parts[0] if len(path.relative_to(root).parts) > 1 else ''
    try: model = granny.read(path)
    except (granny.GrannyError, OSError) as error:
        return {**entry, 'kind': 'damaged', 'notes': [f'{error} Reinstall or copy this file again.']}
    points = sum(len(m.points) for m in model.meshes)
    entry.update(points=points, bones=len(model.bones), seconds=round(model.duration, 3))
    category = CATEGORIES.get(folder)
    if model.tracks and not re.search(r'_lod\d+$', path.stem.lower()):
        # HUMAN.LST names motions without the 'H_Male_' prefix.
        return {**entry, 'kind': 'motion', 'actions': motions.get(name, []) if sex else []}
    if not points: return {**entry, 'kind': 'empty', 'notes': ['The file has neither a visible mesh nor a motion.']}
    entry['body_id'], entry['colour'] = models.get(re.sub(r'_lod\d+$', '', path.stem.lower()), (None, None))
    if model.texture:
        texture = find_texture(model.texture, available)
        if texture: entry['texture'] = texture.relative_to(root).as_posix()
        else: entry['notes'].append(f'Its texture {model.texture} is missing. Copy it into the Maps folder; until then the item is plain grey.')
    else: entry['notes'].append('The file names no texture; the item is plain grey.')
    if any(not len(m.weights) for m in model.meshes) and len(model.bones) > 3: entry['notes'].append('Part of the mesh is not attached to a bone.')
    if category: return {**entry, 'kind': category if category == 'creature' or name == '' else 'body'}
    if sex:
        slot = wearable_slot(name); entry.update(kind='clothing', slot=slot)
        if slot is None: entry['notes'].append('Its slot could not be told from the name. Choose one to equip it.')
        elif slot in NOT_ANIMATED: entry['notes'].append('The classic client shows this slot on the paperdoll only, so there is nothing to animate.')
        entry['equip'] = slot not in NOT_ANIMATED
        return entry
    held = carried_kind(name); entry.update(kind='equipment', held=held, slot=None if held is None else 'OneHanded' if held == 'weapon1h' else 'TwoHanded', equip=held is not None)
    if held is None: entry['notes'].append('Lights and books have no hand position yet, so they can be viewed but not equipped.')
    return entry


class Library:
    """Entries of one folder, filled by a background thread."""

    def __init__(self, cache):
        self.cache, self.lock = Path(cache), threading.Lock()
        self.root, self.entries, self.total, self.done, self.error, self.run = None, {}, 0, 0, '', 0

    def open(self, folder):
        root = Path(folder).expanduser()
        if root.is_file() and root.suffix.lower() == '.grn': root, only = root.parent, root
        else: only = None
        if not root.is_dir(): raise ValueError('That folder does not exist. Paste the path of the client\'s Models folder.')
        root = root.resolve()
        nested = next((p for p in root.iterdir() if p.is_dir() and p.name.lower() == 'models'), None)
        if only is None and nested and not any(root.glob('*.grn')): root = nested        # the client folder itself was chosen
        # A single file still needs the Maps folder beside its category folder.
        if only is not None and (root.parent/'Maps').is_dir(): root = root.parent
        files = [only] if only else sorted(p for p in root.rglob('*') if p.suffix.lower() == '.grn')
        if not files: raise ValueError('No .grn models in that folder. It is usually called Models and holds Humans, Others and Maps.')
        with self.lock:
            self.run += 1; run = self.run
            self.root, self.entries, self.total, self.done, self.error = root, {}, len(files), 0, ''
        threading.Thread(target=self._scan, args=(run, root, files), daemon=True).start()
        return self.state()

    def _scan(self, run, root, files):
        try:
            store = self.cache/(hashlib.sha1(str(root).lower().encode()).hexdigest()[:16]+'.json')
            try: saved = json.loads(store.read_text(encoding='utf-8'))
            except (OSError, ValueError): saved = {}
            old = saved.get('files', {}) if saved.get('version') == VERSION else {}
            models, motions = tables(root); available = textures(root)
            stamp = hashlib.sha1('|'.join(sorted(available)).encode()).hexdigest()
            if saved.get('textures') != stamp: old = {}
            fresh = {}
            for path in files:
                if self.run != run: return
                info = path.stat(); key = path.relative_to(root).as_posix(); mark = [info.st_size, info.st_mtime_ns]
                entry = old[key]['entry'] if old.get(key, {}).get('mark') == mark else describe(path, root, models, motions, available)
                fresh[key] = {'mark': mark, 'entry': entry}
                with self.lock:
                    if self.run != run: return
                    self.entries[entry['id']] = entry; self.done += 1
            if len(files) > 1 or not saved:
                self.cache.mkdir(parents=True, exist_ok=True); part = store.with_suffix('.part')
                part.write_text(json.dumps({'version': VERSION, 'textures': stamp, 'files': fresh}), encoding='utf-8'); part.replace(store)
        except Exception as error:                       # shown in the window instead of a silent half-filled library
            with self.lock:
                if self.run == run: self.error = f'Reading the folder stopped: {error}'

    def state(self, since=0):
        with self.lock:
            return {'folder': str(self.root) if self.root else '', 'total': self.total, 'done': self.done, 'error': self.error, 'run': self.run,
                    'items': list(self.entries.values())[since:]}

    def entry(self, identity):
        with self.lock: found = self.entries.get(identity)
        if not found: raise ValueError('That model is not in the open folder.')
        return found

    def path(self, entry): return self.root/entry['file']
    def texture(self, entry): return self.root/entry['texture'] if entry.get('texture') else None
