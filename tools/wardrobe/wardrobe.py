"""What the Wardrobe does, without HTTP: previews, equipping through Blender, saved outfits and exports."""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time

import fitting
import glb
from library import Library
from spritemotion import granny

ROOT = Path(__file__).resolve().parents[2]
LAB = ROOT/'tools/fit-lab'
sys.path[:0] = [str(LAB), str(ROOT/'tools/uo-content')]
from adjustments import atomic_write, validate                         # noqa: E402  the lab's own rules for a saved fit
import pipeline                                                         # noqa: E402

outfit_tool = fitting.outfit
LAYERS = outfit_tool.LAYERS
SCHEMA = 'spritemotion.outfit'
BOTH_HANDS = {'polearm', 'axe2h', 'bow'}
LOW = getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0)
FIT_FIELDS = {'offset', 'rotate', 'scale', 'depth_scale'}


def slug(name): return re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[:60]


def check_outfit(doc):
    """The outfit document, or an error the window can show. Unknown fields are refused so a save never loses data silently."""
    if not isinstance(doc, dict) or doc.get('schema') != SCHEMA or doc.get('schema_version') != 1: raise ValueError('This is not a SpriteMotion outfit file.')
    if not isinstance(doc.get('name'), str) or not slug(doc['name']): raise ValueError('Give the outfit a name with letters or numbers.')
    if set(doc) - {'schema', 'schema_version', 'name', 'skin', 'worn'} or not isinstance(doc.get('worn'), list): raise ValueError('The outfit file has unknown fields.')
    if not re.fullmatch(r'#[0-9a-fA-F]{6}', doc.get('skin', '#d9a27a')): raise ValueError('The skin colour must be #RRGGBB.')
    slots = [w.get('slot') for w in doc['worn'] if isinstance(w, dict)]
    animated = {l['name'] for l in LAYERS['layers'] if l['animated']}
    if len(slots) != len(doc['worn']) or len(set(slots)) != len(slots) or not set(slots) <= animated: raise ValueError('An outfit wears at most one item per slot.')
    for worn in doc['worn']:
        if set(worn) - {'slot', 'source', 'file', 'title', 'held', 'dye', 'fit'} or worn.get('source') not in ('granny', 'starter'): raise ValueError('The outfit file has unknown fields.')
        if not isinstance(worn.get('file'), str) or '..' in Path(worn['file']).parts or Path(worn['file']).anchor: raise ValueError('Item files are stored relative to their library.')
        if worn.get('dye') and not re.fullmatch(r'#[0-9a-fA-F]{6}', worn['dye']): raise ValueError('A dye must be #RRGGBB.')
        if set(worn.get('fit') or {}) - FIT_FIELDS: raise ValueError('The outfit file has unknown fit fields.')
        validate({'parts': {'item': worn.get('fit') or {}}, 'items': {}})
    return doc


class Wardrobe:
    def __init__(self, home=None):
        self.home = Path(home) if home else pipeline._paths.work_root()/'wardrobe'
        self.home = pipeline._paths.external_path(self.home)
        self.library = Library(self.home/'index'); self.player = self.home/'player'; self.lock = threading.Lock(); self.blender = threading.Lock()
        self.jobs = {}; self.starters = self._starters()
        settings = self._settings()
        folder = os.environ.get('SPRITEMOTION_GRANNY_MODELS') or settings.get('folder')
        if folder:
            try: self.library.open(folder)
            except ValueError: pass                                    # the window asks for the folder again

    def _settings(self):
        try: return json.loads((self.home/'settings.json').read_text(encoding='utf-8'))
        except (OSError, ValueError): return {}

    def open(self, folder):
        state = self.library.open(folder)
        atomic_write(self.home/'settings.json', json.dumps({'folder': state['folder']}).encode()); return state

    # ---------- library ----------
    def _starters(self):
        folder = ROOT/'examples/cc0-starter'; mapping = json.loads((folder/'outfit-mapping.json').read_text(encoding='utf-8'))
        parts = {p['code']: p for p in mapping['parts']}; out = {}
        for item in json.loads((folder/'catalog.json').read_text(encoding='utf-8'))['items']:
            part = parts.get(item['id'])
            if item['kind'] != 'animated' or part is None: continue
            held = part['studio_part'] if part['name'] in outfit_tool.HELD else None
            out['starter-'+item['id']] = {'id': 'starter-'+item['id'], 'file': item['asset'], 'title': item['id'].replace('-', ' ').capitalize(), 'sex': '', 'kind': 'equipment' if held else 'clothing',
                                          'slot': part['name'], 'held': held, 'equip': True, 'notes': [], 'actions': [], 'body_id': None, 'texture': None, 'source': 'starter', 'code': item['id']}
        return out

    def entry(self, identity): return self.starters.get(identity) or self.library.entry(identity)

    def find(self, source, file):
        entries = self.starters.values() if source == 'starter' else self.library.state()['items']
        return next((e for e in entries if e['file'].lower() == file.lower()), None)

    def preview(self, identity, motion=None):
        """A GLB in the model's own space, for the thumbnail and the large view."""
        if identity in self.starters: return (ROOT/'examples/cc0-starter'/self.starters[identity]['file']).read_bytes()
        entry = self.library.entry(identity); source = self.library.path(entry); clips = []; model = granny.read(source)
        if entry['kind'] == 'motion':
            clips = [(entry['title'], model)]; body = self.body_for(entry)
            if body is None: raise ValueError('No body in this folder matches this motion.')
            entry, model = body, granny.read(self.library.path(body))
        elif motion:
            clip = self.library.entry(motion); clips = [(clip['title'], granny.read(self.library.path(clip)))]
        return glb.write(model, self.library.texture(entry), motions=clips)

    def body_for(self, motion):
        """The body a motion was made for: the human of that sex, else the creature whose name the motion starts with."""
        items = self.library.state()['items']
        if motion['sex']: return next((e for e in items if Path(e['file']).stem.lower() == f'h_{motion["sex"]}_lod2'), None)
        stem = Path(motion['file']).stem.lower(); best = None
        for e in items:
            base = re.sub(r'_lod\d+$', '', Path(e['file']).stem.lower())
            if e['kind'] == 'creature':
                shared = len(os.path.commonprefix([base, stem]))
                if shared >= 6 and (best is None or shared > best[0]): best = (shared, e)
        return best[1] if best else None

    # ---------- equip ----------
    def plan(self, worn):
        """(fitted id, catalogue item, mapping part, whole mapping) of a worn entry; converts the model when needed."""
        entry = self.find(worn['source'], worn['file'])
        if entry is None: raise ValueError(f'{worn.get("title") or worn["file"]} is not in the open library. Open the folder it came from.')
        if worn['source'] == 'starter':
            mapping = json.loads((ROOT/'examples/cc0-starter/outfit-mapping.json').read_text(encoding='utf-8'))
            part = next(p for p in mapping['parts'] if p['code'] == entry['code']); source = ROOT/'examples/cc0-starter'/entry['file']
            if worn['slot'] != part['name']: raise ValueError(f'{entry["title"]} belongs in the {part["name"]} slot.')
        else:
            if not entry['equip']: raise ValueError((entry['notes'] or ['This model cannot be worn.'])[-1])
            source, _ = fitting.convert(self.library, entry, self.home/'converted', worn.get('dye')); part = fitting.part_for(entry, worn['slot'])
            mapping = fitting.mapping([])
        rules = json.dumps([part, mapping['bones'], mapping.get('fit'), pipeline.render_fingerprint()], sort_keys=True)
        identity = f'{slug(entry["title"])[:24]}-{hashlib.sha256(source.read_bytes()+rules.encode()).hexdigest()[:12]}'
        part = {**part, 'code': identity}; mapping = {**mapping, 'parts': [part]}
        return identity, {'id': identity, 'slot': worn['slot'], 'part': identity, 'family': entry['title'], 'files': [str(source)]}, part, mapping

    def fitted(self, identity): return self.player/'items'/f'{identity}.glb'

    def equip(self, request):
        """Start fitting. Returns at once with the finished item when it was fitted before."""
        worn = {k: request.get(k) for k in ('source', 'file', 'slot', 'title', 'dye')}
        entry = self.find(worn['source'], worn['file'] or '')
        if entry is None: raise ValueError('That model is not in the open library.')
        if not entry['equip']: raise ValueError((entry['notes'] or [f'{entry["title"]} is a {entry["kind"]}, not something a character wears.'])[-1])
        worn['slot'] = worn['slot'] or entry['slot']
        if not worn['slot']: raise ValueError('Choose a slot for this item first.')
        identity, item, part, mapping = self.plan(worn)
        result = {'id': identity, 'slot': worn['slot'], 'file': entry['file'], 'source': worn['source'], 'title': entry['title'], 'dye': worn['dye'], 'held': entry['held'],
                  'part': {k: part[k] for k in ('studio_part', 'offset', 'rotate', 'scale', 'depth_scale', 'bind') if k in part}, 'url': f'/media/fitted/{identity}.glb'}
        if self.fitted(identity).is_file() and (self.player/'body.glb').is_file(): return {'state': 'complete', 'result': result}
        return self._start('equip', lambda job: self._fit([item], mapping) or result)

    def _fit(self, items, mapping):
        with self.blender:                                                # one Blender at a time: the manifest is shared
            folder = self.home/'fitting'; folder.mkdir(parents=True, exist_ok=True)
            (folder/'mapping.json').write_text(json.dumps(mapping), encoding='utf-8')
            (folder/'lab-items.json').write_text(json.dumps({'pack': 'wardrobe', 'mapping': str(folder/'mapping.json'), 'items': items}), encoding='utf-8')
            done = subprocess.run([pipeline.blender_path(), '-b', '--factory-startup', '--disable-autoexec', '--python-exit-code', '1', '--python', str(LAB/'export_blender.py'),
                                   '--', str(folder/'lab-items.json'), str(self.player)], capture_output=True, text=True, cwd=ROOT, creationflags=LOW)
            (folder/'blender.log').write_text(done.stdout+done.stderr, encoding='utf-8')
            missing = [i['family'] for i in items if not self.fitted(i['id']).is_file()]
            if done.returncode or missing:
                lines = [l for l in (done.stdout+done.stderr).splitlines() if re.match(r'\w*(Error|Exception):', l.strip())]
                raise RuntimeError(f'Blender could not fit {", ".join(missing) or "the item"}: {lines[-1].strip() if lines else "see "+str(folder/"blender.log")}')

    def ensure_player(self):
        """The animated UO body, exported once."""
        if (self.player/'body.glb').is_file() and (self.player/'manifest.json').is_file(): return {'state': 'complete'}
        return self._start('player', lambda job: self._fit([], fitting.mapping([])))

    # ---------- background work ----------
    def _start(self, kind, work):
        identity = f'{kind}-{time.time_ns():x}'; job = {'id': identity, 'kind': kind, 'state': 'running', 'started': time.time(), 'text': ''}
        with self.lock:
            for old in [k for k, v in self.jobs.items() if v['state'] != 'running'][:-20]: del self.jobs[old]
            self.jobs[identity] = job

        def run():
            try: result = work(job); update = {'state': 'complete', 'result': result}
            except (ValueError, RuntimeError, OSError, SystemExit) as error: update = {'state': 'failed', 'error': str(error)}
            except Exception as error: update = {'state': 'failed', 'error': f'{type(error).__name__}: {error}'}
            with self.lock: job.update(update, seconds=round(time.time()-job['started'], 1))
        threading.Thread(target=run, daemon=True).start()
        with self.lock: return dict(job)

    def job(self, identity):
        with self.lock:
            if identity not in self.jobs: raise ValueError('That task is no longer known; the server was restarted.')
            return copy.deepcopy(self.jobs[identity])

    # ---------- outfits ----------
    def outfits(self):
        found = []
        for path in sorted((self.home/'outfits').glob('*.json')):
            try: doc = json.loads(path.read_text(encoding='utf-8')); found.append({'key': path.stem, 'name': doc['name'], 'items': len(doc['worn']), 'saved': path.stat().st_mtime})
            except (OSError, ValueError, KeyError, TypeError): found.append({'key': path.stem, 'name': f'{path.stem} (cannot be read)', 'items': 0, 'saved': 0})
        return found

    def save(self, doc, replace=False):
        check_outfit(doc); path = self.home/'outfits'/f'{slug(doc["name"])}.json'
        if path.exists():
            if not replace: raise FileExistsError(f'An outfit named {doc["name"]} exists.')
            old = path.read_bytes(); atomic_write(self.home/'outfits/earlier'/f'{path.stem}-{int(time.time())}.json', old)      # replaced versions stay
        atomic_write(path, json.dumps(doc, indent=1).encode()); return {'key': path.stem, 'path': str(path)}

    def load(self, key):
        path = self.home/'outfits'/f'{slug(key)}.json'
        if not path.is_file(): raise ValueError('That outfit no longer exists.')
        return check_outfit(json.loads(path.read_text(encoding='utf-8')))

    # ---------- export ----------
    def export(self, request):
        doc = check_outfit(request['outfit']); actions = outfit_tool.parse_actions('full' if request.get('actions') == 'full' else ','.join(str(int(a)) for a in request['actions']))
        if not doc['worn']: raise ValueError('Equip something first; there is nothing to export.')
        return self._start('export', lambda job: self._export(job, doc, actions))

    def _export(self, job, doc, actions):
        from types import SimpleNamespace as Args
        name = slug(doc['name']); work = self.home/'exports'/name; catalog = {'pack': 'wardrobe', 'items': []}; parts, adjustments, items = [], {'parts': {}, 'items': {}}, []
        bones = None
        for worn in doc['worn']:
            identity, item, part, mapping = self.plan(worn)
            catalog['items'].append(item); parts.append(part); items.append(identity)
            if worn['source'] == 'granny': bones = mapping['bones']
            if worn.get('fit'): adjustments['parts'][identity] = worn['fit']
        full = fitting.mapping(parts) if bones else {**mapping, 'parts': parts}
        work.mkdir(parents=True, exist_ok=True); catalog['mapping'] = str(work/'mapping.json')
        for file, data in (('mapping.json', full), ('lab-items.json', catalog), ('adjustments.json', adjustments), ('outfit.json', doc)): atomic_write(work/file, json.dumps(data, indent=1).encode())
        job['text'] = f'Rendering {len(items)} items, {len(actions)} actions'
        command = [sys.executable, str(ROOT/'tools/whole-outfit/run.py'), 'build', '--catalog', str(work/'lab-items.json'), '--adjustments', str(work/'adjustments.json'), '--work', str(work/'work'),
                   '--actions', 'full' if len(actions) == 35 else ','.join(map(str, actions)), '--parallel', '3', *items]
        done = subprocess.run(command, capture_output=True, text=True, cwd=ROOT, creationflags=LOW)
        (work/'build.log').write_text(done.stdout+done.stderr, encoding='utf-8')
        if done.returncode: raise RuntimeError((done.stderr.strip().splitlines() or done.stdout.strip().splitlines() or ['The render failed.'])[-1])
        final = work/'finished'; shutil.rmtree(final, ignore_errors=True); results = []
        for n, action in enumerate(actions):
            job['text'] = f'Assembling action {n+1} of {len(actions)}'
            outfit_tool.export(Args(catalog=str(work/'lab-items.json'), work=str(work/'work'), out=str(final), name=f'action-{action:02d}', action=action, items=','.join(items), skin=doc.get('skin', outfit_tool.SKIN),
                                    scale=4, directions='0,1,2,3,4', background='#1e2128'))
            report = json.loads((final/f'action-{action:02d}'/'export.json').read_text(encoding='utf-8'))
            results.append({'action': action, 'gif': f'/media/export/{name}/action-{action:02d}/action-{action:02d}.gif', 'checks': report.get('checks', report)})
        jobs = json.loads((work/'work/jobs.json').read_text(encoding='utf-8')); (final/'items').mkdir(parents=True, exist_ok=True); checked = []
        for worn, identity in zip(doc['worn'], items):
            folder = work/'work'/jobs[identity]['path']; valid = json.loads((folder/'validation.json').read_text(encoding='utf-8'))
            shutil.copy2(folder/'item.vd', final/'items'/f'{worn["slot"].lower()}-{slug(worn["title"])}.vd')
            checked.append({'slot': worn['slot'], 'title': worn['title'], **{k: valid[k] for k in ('frames', 'clipped_frames', 'empty_frames', 'vd_alpha_and_anchor_roundtrip')}})
        shutil.copy2(work/'outfit.json', final/'outfit.json')
        return {'folder': str(final), 'actions': results, 'items': checked}
