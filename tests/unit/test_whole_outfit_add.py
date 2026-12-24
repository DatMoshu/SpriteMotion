"""Authoring a new item on the UO rest pose: `add` writes a valid pack, and `preview` explains wrong units or position."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import jsonschema
import pytest
from spritemotion import schemas

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('whole_outfit_add', ROOT/'tools/whole-outfit/run.py')
run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)


def add(pack, model, item='cap', slot='Helm', held=None):
    run.add(SimpleNamespace(pack=str(pack), id=item, slot=slot, file=str(model), held=held))


@pytest.fixture
def model(tmp_path):
    path = tmp_path/'cap.glb'; path.write_bytes(b'glTF'); return path


def test_add_writes_a_valid_pack_that_the_catalogue_loader_reads(tmp_path, model):
    pack = tmp_path/'My items'; add(pack, model); add(pack, model, 'blade', 'OneHanded')
    mapping = json.loads((pack/'outfit-mapping.json').read_text())
    jsonschema.validate(mapping, schemas.load_file('asset-pack.schema.json'))
    cap, blade = mapping['parts']
    assert (cap['space'], cap['bind'], cap['uo_layer']) == ('target', 'canonical', 6)
    assert (blade['studio_part'], blade['place']) == ('weapon1h', 'canonical')
    catalog = run.load_catalog(str(pack))
    assert [i['id'] for i in catalog['items']] == ['cap', 'blade'] and Path(catalog['items'][0]['files'][0]) == model


def test_adding_again_replaces_the_file_and_keeps_a_tuned_fit(tmp_path, model):
    pack = tmp_path/'pack'; add(pack, model); path = pack/'outfit-mapping.json'
    mapping = json.loads(path.read_text()); mapping['parts'][0]['offset'] = [0, 0, .02]; path.write_text(json.dumps(mapping))
    newer = tmp_path/'cap2.glb'; newer.write_bytes(b'glTF'); add(pack, newer)
    assert json.loads(path.read_text())['parts'][0]['offset'] == [0, 0, .02]
    assert [Path(i['files'][0]) for i in run.load_catalog(str(pack))['items']] == [newer]
    with pytest.raises(SystemExit, match='already a Helm item'): add(pack, model, 'cap', 'Hair')


@pytest.mark.parametrize('slot, held, message', [('Ring', None, 'not an animated slot'), ('Hat', None, 'not an animated slot'),
                                                 ('Helm', 'shield', 'only for OneHanded'), ('TwoHanded', 'weapon1h', 'must be one of')])
def test_add_explains_a_wrong_slot(tmp_path, model, slot, held, message):
    with pytest.raises(SystemExit, match=message): add(tmp_path/'pack', model, 'thing', slot, held)
    assert not (tmp_path/'pack').exists()


def test_every_animated_slot_has_a_binder_part_the_model_knows():
    import ast
    tree = ast.parse((ROOT/'third_party/UO_Model3D_v13/pipeline/uo_bind_item.py').read_text(encoding='utf-8'))
    tables = [n.value for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') in ('PARTS', 'RIGID')]
    known = {key.value for table in tables for key in table.keys}
    for layer in run.LAYERS['layers']:
        if not layer['animated']: continue
        part = run.new_part('thing', layer['name'])
        assert part.get('bind_part', {'helm': 'hat'}.get(part['studio_part'], part['studio_part'])) in known, layer['name']
    starter = json.loads((ROOT/'examples/cc0-starter/outfit-mapping.json').read_text(encoding='utf-8'))
    for part in starter['parts']:
        if part.get('bind') == 'canonical':
            assert part.get('bind_part', {'helm': 'hat'}.get(part['studio_part'], part['studio_part'])) in known, part['code']


def box(low, high, vertices=900): return {'low': low, 'high': high, 'vertices': vertices}


def test_preview_warnings_name_the_problem():
    warn = lambda b: ' '.join(run.placement_warnings(b, run.BODY_BOX))
    assert warn(box([-.15, -.26, 1.72], [.19, .15, 1.93])) == ''
    assert 'centimetres' in warn(box([-15, -26, 172], [19, 15, 193]))
    assert 'in metres' in warn(box([0, 0, 0], [.002, .002, .002]))
    assert 'away from the body' in warn(box([2, 0, 1], [2.3, .2, 1.2]))
    assert 'decimate' in warn(box([-.15, -.26, 1.72], [.19, .15, 1.93], 50000))
