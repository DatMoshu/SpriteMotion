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


def test_uo_layer_names_draw_cloak_first_and_weapons_last():
    ranks = [run.draw_rank(s) for s in ('Cloak', 'Shirt', 'OuterTorso', 'Helm', 'OneHanded')]
    assert ranks == sorted(ranks)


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
