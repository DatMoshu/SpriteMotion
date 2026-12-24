"""Whole-outfit compositing order: pack slot names and UO layer names (the CC0 starter) both resolve."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('whole_outfit_run', ROOT / 'tools/whole-outfit/run.py')
run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)


def test_pack_slot_names_keep_their_order():
    assert run.draw_rank('back') < run.draw_rank('chest') < run.draw_rank('helm')


def order(slots, facing):
    return sorted(slots, key=lambda s: run.draw_rank(s, facing))


def test_the_cloak_is_behind_the_clothes_only_when_the_character_faces_the_viewer():
    worn = ['Cloak', 'Shirt', 'Pants', 'Hair']
    assert order(worn, 0)[0] == 'Cloak' and run.FACINGS[0] == 'SE'
    for stored in (1, 2, 3, 4):
        assert order(worn, stored)[-1] == 'Cloak'


def test_headwear_covers_hair_and_weapons_cover_the_shirt_in_every_facing():
    for facing in (*range(5), 'N', 'NE', 'E'):
        assert run.draw_rank('Hair', facing) < run.draw_rank('Helm', facing)
        assert run.draw_rank('Shirt', facing) < run.draw_rank('OneHanded', facing)


def test_a_pack_back_slot_moves_with_the_cloak():
    assert order(['chest', 'back', 'legs'], 0)[0] == 'back'
    assert order(['chest', 'back', 'legs'], 4)[-1] == 'back'


def test_draw_order_lists_the_same_known_layers_for_every_facing():
    import jsonschema
    from spritemotion import schemas
    jsonschema.validate(run.LAYERS, schemas.load_file('equipment-slots.schema.json'))
    names = {layer['name'] for layer in run.LAYERS['layers'] if layer['name'] != 'Mount'}
    for facing in (*run.FACINGS, 'N', 'NE', 'E'):
        assert set(run.uo_order(facing)) == names


def test_every_cc0_starter_slot_has_a_rank():
    import json
    catalog = json.loads((ROOT / 'examples/cc0-starter/outfit-mapping.json').read_text(encoding='utf-8'))
    for part in catalog['parts']:
        if part.get('code') == 'mount':
            continue
        run.draw_rank(part['name'])


def test_unknown_slot_is_reported():
    with pytest.raises(ValueError, match='Unknown slot'):
        run.draw_rank('Nowhere')


def test_client_colours_are_five_bit_with_hard_edges():
    from PIL import Image
    image = Image.new('RGBA', (2, 1)); image.putdata([(201, 13, 255, 255), (90, 90, 90, 100)])
    assert list(run.client_colours(image).get_flattened_data()) == [(206, 8, 255, 255), (0, 0, 0, 0)]


def test_skin_ramp_keeps_the_shape_and_orders_brightness():
    from PIL import Image
    image = Image.new('RGBA', (3, 1)); image.putdata([(60, 60, 60, 255), (190, 190, 190, 255), (9, 9, 9, 0)])
    dark, light, clear = run.skin_tone(image, '#c68e66').get_flattened_data()
    assert sum(dark) < sum(light) and light[0] > light[1] > light[2] and clear[3] == 0
    assert run.skin_tone(image, 'none') is image
    with pytest.raises(ValueError): run.skin_tone(image, 'tan')


def test_gif_keeps_every_colour_and_pixel_of_a_small_palette(tmp_path):
    from PIL import Image, ImageChops
    frames = []
    for k in range(3):
        image = Image.new('RGB', (12, 8), (30, 33, 40))
        for x in range(12): image.putpixel((x, k), (8*x, 200-8*k, 66))
        frames.append(image)
    assert run.save_gif(tmp_path/'a.gif', frames, [80, 80, 640]) == 0
    with Image.open(tmp_path/'a.gif') as gif:
        assert gif.n_frames == 3
        for k, frame in enumerate(frames):
            gif.seek(k); assert ImageChops.difference(gif.convert('RGB'), frame).getbbox() is None
        assert gif.info['duration'] == 640


def test_enlarging_repeats_whole_pixels():
    from PIL import Image
    image = Image.new('RGBA', (256, 256)); image.putpixel((10, 10), (255, 0, 0, 255)); image.putpixel((11, 10), (0, 0, 255, 255))
    big = run.enlarge(image, (10, 10, 12, 11), 4)
    assert big.size == (8, 4) and set(big.get_flattened_data()) == {(255, 0, 0, 255), (0, 0, 255, 255)}


def test_actions_and_catalog_shortcuts():
    assert run.parse_actions(None) == list(run.ACTIONS) and run.parse_actions('9,0') == [0, 9] and len(run.parse_actions('full')) == 35
    with pytest.raises(ValueError): run.parse_actions('35')
    catalog = run.load_catalog('cc0-starter')
    assert Path(catalog['mapping']).is_file() and all(Path(f).is_file() for i in catalog['items'] for f in i['files'])
    assert {'cap', 'cloak', 'hair'} <= {i['id'] for i in catalog['items']}


def test_a_changed_model_file_changes_the_build_signature(tmp_path):
    model = tmp_path/'item.glb'; model.write_bytes(b'one'); first = run.signature({'a': 1}, ['r'], [model])
    assert run.signature({'a': 1}, ['r'], [model]) == first
    model.write_bytes(b'two'); assert run.signature({'a': 1}, ['r'], [model]) != first
    assert run.signature({'a': 1}, ['other renderer'], [model]) != run.signature({'a': 1}, ['r'], [model])
