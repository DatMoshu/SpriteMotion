"""The Wardrobe without Blender or game data: indexing, conversion, slot rules, saved outfits and the local server."""
import http.client
import importlib.util
import json
from pathlib import Path
import struct
import sys
import threading
import time
from http.server import ThreadingHTTPServer

import jsonschema
import numpy as np
import pytest
from spritemotion import schemas

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tools/wardrobe'))
import fitting                                                         # noqa: E402
import glb                                                             # noqa: E402
import wardrobe as core                                                # noqa: E402
from spritemotion import granny                                        # noqa: E402


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT/path); module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module); return module


grn = load('grn_writer', 'tests/fixtures/grn_writer.py')
server = load('wardrobe_server', 'tools/wardrobe/run.py')
SKELETON = [('Bip01', -1, (0, 0, 0)), ('Bip01 Pelvis', 0, (0, 0, .94)), ('Bip01 Spine2', 1, (0, 0, .32)), ('Bip01 Neck', 2, (0, 0, .15)), ('Bip01 Head', 3, (0, 0, .11))]
PATCH = [(((0, 0, 1.2), (.1, 0, 1.2), (0, 0, 1.4)), 2)]


@pytest.fixture
def client(tmp_path):
    """A pretend 3D client folder."""
    from PIL import Image
    models = tmp_path/'client/Models'
    grn.write(models/'Humans/H_Male_LOD2.grn', SKELETON, PATCH, 'UT128_body.tga')
    grn.write(models/'Others/h_male_cloak_lod2.grn', SKELETON[:3], PATCH, 'UT128_cloak.tga')
    grn.write(models/'Others/h_male_armor_plate_lod2.grn', SKELETON[:3], PATCH, 'UT128_gone.tga')
    grn.write(models/'Others/weapon_sword_long_lod2.grn', [('grip', -1, (0, 0, 0))], [(((0, 0, 0), (0, 1, 0), (.05, 0, 0)), 0)], 'UT128_cloak.tga')
    grn.write(models/'Humans/H_Male_Walk_01.grn', SKELETON, tracks=[(1, (0., 1.), ((0, 0, .9), (0, 0, 1.)))])
    (models/'Others/h_male_boots_lod2.grn').write_bytes(b'cut short')
    (models/'Maps').mkdir(); Image.new('L', (4, 4), 200).convert('RGB').save(models/'Maps/UT128_cloak.tga'); Image.new('RGB', (4, 4)).save(models/'Maps/UT128_body.tga')
    (models/'HUMAN.LST').write_text('0\tWalk_01\n'); return tmp_path/'client'


@pytest.fixture
def ward(client, tmp_path, monkeypatch):
    monkeypatch.delenv('SPRITEMOTION_GRANNY_MODELS', raising=False)
    w = core.Wardrobe(tmp_path/'home'); w.open(client); settle(w.library); return w


def settle(library):
    end = time.time()+20
    while library.state()['done'] < library.state()['total'] and not library.state()['error']:
        assert time.time() < end; time.sleep(.01)
    assert not library.state()['error']


def named(ward, part): return next(e for e in ward.library.state()['items'] if part in e['file'].lower())


def document(blob):
    size = struct.unpack('<I', blob[12:16])[0]; return json.loads(blob[20:20+size])


def test_the_index_names_every_file_and_explains_problems(ward):
    kinds = {Path(e['file']).stem.lower(): (e['kind'], e['slot'], e['equip']) for e in ward.library.state()['items']}
    assert kinds == {'h_male_lod2': ('body', None, False), 'h_male_cloak_lod2': ('clothing', 'Cloak', True), 'h_male_armor_plate_lod2': ('clothing', None, True),
                     'weapon_sword_long_lod2': ('equipment', 'OneHanded', True), 'h_male_walk_01': ('motion', None, False), 'h_male_boots_lod2': ('damaged', None, False)}
    assert named(ward, 'walk')['actions'] == [0]
    assert 'missing' in named(ward, 'armor_plate')['notes'][0] and 'Copy it into the Maps folder' in named(ward, 'armor_plate')['notes'][0]


def test_the_client_folder_is_never_written(client, tmp_path):
    before = {p: p.stat().st_mtime_ns for p in client.rglob('*')}
    w = core.Wardrobe(tmp_path/'home2'); w.open(client); settle(w.library); cloak = named(w, 'cloak')
    w.plan({'source': 'granny', 'file': cloak['file'], 'slot': 'Cloak'}); w.preview(cloak['id'], named(w, 'walk')['id'])
    assert before == {p: p.stat().st_mtime_ns for p in client.rglob('*')}


def test_a_garment_becomes_a_valid_pack_item_with_the_full_skeleton(ward):
    identity, item, part, mapping = ward.plan({'source': 'granny', 'file': named(ward, 'cloak')['file'], 'slot': 'Cloak'})
    jsonschema.validate(mapping, schemas.load_file('asset-pack.schema.json'))
    assert part['conform'] == 'cloak' and part['bind'] == 'canonical' and item['slot'] == 'Cloak' and part['code'] == identity
    made = document(Path(item['files'][0]).read_bytes()); assert 'Bip01 Head' in {n.get('name') for n in made['nodes']}      # the garment itself stops at the chest
    assert made['images'] and ward.plan({'source': 'granny', 'file': named(ward, 'cloak')['file'], 'slot': 'Cloak'})[0] == identity


def test_a_dye_makes_a_different_item(ward):
    plain, dyed = (ward.plan({'source': 'granny', 'file': named(ward, 'cloak')['file'], 'slot': 'Cloak', 'dye': d})[0] for d in (None, '#803020'))
    assert plain != dyed


def test_every_wearable_slot_has_a_fit_rule():
    for layer in core.LAYERS['layers']:
        if layer['animated'] and layer['name'] not in ('OneHanded', 'TwoHanded', 'Backpack'):
            assert layer['name'] in fitting.CONFORM or layer['name'] in ('Face', 'Talisman', 'Ring', 'Bracelet', 'Earrings'), layer['name']
    for sex in fitting.GIRTH: assert set(fitting.GIRTH[sex]) <= {b['target'].split('.')[0] for b in fitting.BONES.values()}


def test_wrong_slots_and_unusable_files_say_why(ward):
    with pytest.raises(ValueError, match='held in a hand'): ward.plan({'source': 'granny', 'file': named(ward, 'sword')['file'], 'slot': 'Cloak'})
    with pytest.raises(ValueError, match='Reinstall or copy'): ward.equip({'source': 'granny', 'file': named(ward, 'boots')['file']})
    with pytest.raises(ValueError, match='not something a character wears'): ward.equip({'source': 'granny', 'file': named(ward, 'humans/h_male_lod2')['file']})
    with pytest.raises(ValueError, match='Choose a slot'): ward.equip({'source': 'granny', 'file': named(ward, 'armor_plate')['file']})
    with pytest.raises(ValueError, match='not in the open library'): ward.plan({'source': 'granny', 'file': 'Others/other.grn', 'slot': 'Cloak'})


def test_a_preview_can_carry_a_motion(ward):
    made = document(ward.preview(named(ward, 'walk')['id'])); assert len(made['animations']) == 1 and made['meshes']


def test_texture_coordinates_and_axes_reach_the_glb_unchanged(tmp_path):
    model = granny.read(grn.write(tmp_path/'t.grn', SKELETON[:3], PATCH)); blob = glb.write(model, None); made = document(blob); start = 20+struct.unpack('<I', blob[12:16])[0]+8

    def values(name):
        a = made['accessors'][made['meshes'][0]['primitives'][0]['attributes'][name]]; v = made['bufferViews'][a['bufferView']]; n = {'VEC2': 2, 'VEC3': 3}[a['type']]
        return np.frombuffer(blob, '<f4', a['count']*n, start+v.get('byteOffset', 0)+a.get('byteOffset', 0)).reshape(-1, n)
    np.testing.assert_allclose(sorted(values('TEXCOORD_0').tolist()), [[0, 0], [0, 1], [1, 0]])
    np.testing.assert_allclose(values('POSITION')[:, 1].max(), 1.4, atol=1e-6)                                                         # glTF is Y up


OUTFIT = {'schema': 'spritemotion.outfit', 'schema_version': 1, 'name': 'Red traveller', 'skin': '#d9a27a',
          'worn': [{'slot': 'Cloak', 'source': 'granny', 'file': 'Others/h_male_cloak_lod2.grn', 'title': 'Cloak', 'held': None, 'dye': '#803020', 'fit': {'offset': [0, 0, .01], 'scale': 1.05}}]}


def test_saved_outfits_match_the_schema_reload_and_keep_replaced_versions(ward):
    jsonschema.validate(OUTFIT, schemas.load_file('outfit.schema.json')); key = ward.save(OUTFIT)['key']; assert ward.load(key) == OUTFIT
    with pytest.raises(FileExistsError): ward.save(OUTFIT)
    ward.save({**OUTFIT, 'worn': []}, replace=True); assert ward.load(key)['worn'] == []
    earlier, = (ward.home/'outfits/earlier').glob('*.json'); assert json.loads(earlier.read_text()) == OUTFIT


@pytest.mark.parametrize('change', [{'extra': 1}, {'name': '!!'}, {'skin': 'red'}, {'schema_version': 2}, {'worn': OUTFIT['worn']*2},
                                    {'worn': [{**OUTFIT['worn'][0], 'file': '../../secret.grn'}]}, {'worn': [{**OUTFIT['worn'][0], 'slot': 'Nose'}]}, {'worn': [{**OUTFIT['worn'][0], 'fit': {'bend': 1}}]}])
def test_a_broken_outfit_is_refused(change):
    with pytest.raises(ValueError): core.check_outfit({**OUTFIT, **change})


def test_the_starter_items_work_without_any_client_folder(tmp_path, monkeypatch):
    monkeypatch.delenv('SPRITEMOTION_GRANNY_MODELS', raising=False); w = core.Wardrobe(tmp_path/'empty')
    assert w.library.state()['total'] == 0 and {'starter-cap', 'starter-cloak'} <= set(w.starters)
    cap = w.starters['starter-cap']; identity, item, part, mapping = w.plan({'source': 'starter', 'file': cap['file'], 'slot': cap['slot']})
    assert Path(item['files'][0]).is_file() and w.preview('starter-cap')[:4] == b'glTF'


def test_the_server_answers_local_pages_only(ward):
    httpd = ThreadingHTTPServer(('127.0.0.1', 0), server.handler(ward)); threading.Thread(target=httpd.serve_forever, daemon=True).start(); port = httpd.server_port

    def ask(method, path, body=None, **headers):
        c = http.client.HTTPConnection('127.0.0.1', port, timeout=20); c.request(method, path, None if body is None else json.dumps(body), {'Content-Type': 'application/json', **{k.replace('_', '-'): v for k, v in headers.items()}})
        r = c.getresponse(); data = r.read(); c.close(); return r.status, data
    here = f'http://127.0.0.1:{port}'
    try:
        assert ask('GET', '/api/library')[0] == 200 and ask('GET', '/')[0] == 200 and ask('GET', '/history.mjs')[0] == 200
        assert ask('GET', '/api/library', Host='evil.example')[0] == 403
        assert ask('POST', '/api/outfit', {'outfit': OUTFIT})[0] == 403 and ask('POST', '/api/outfit', {'outfit': OUTFIT}, Origin='http://evil.example')[0] == 403
        assert ask('POST', '/api/outfit', {'outfit': OUTFIT}, Origin=here)[0] == 200 and ask('POST', '/api/outfit', {'outfit': OUTFIT}, Origin=here)[0] == 409
        for path in ('/../run.py', '/%2e%2e/run.py', '/media/fitted/..%2f..%2fsettings.json', '/media/thumb/..%2fsettings.json'): assert ask('GET', path)[0] == 404, path
        assert ask('POST', '/api/equip', {}, Origin=here)[0] == 400 and ask('POST', '/api/library/open', {'folder': str(ward.home/'nothing')}, Origin=here)[0] == 400
    finally: httpd.shutdown(); httpd.server_close()
