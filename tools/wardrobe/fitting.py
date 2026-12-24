"""Turn a Granny model into an asset-pack item for the UO body: GLB conversion, slot rules and the bone map."""
import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np

import glb
from spritemotion import granny

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location('whole_outfit', ROOT/'tools/whole-outfit/run.py')
outfit = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(outfit)
CONVERTER = 5                                       # raise when the GLB output changes: older cached files are then rebuilt

# Granny held items lie along +Y with the grip at the origin; the UO model wants them upright, cutting edge along +X.
WEAPON = np.array([[0, 0, -1, 0], [-1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 0, 1.]])
SHIELD = np.array([[0, 0, 1, 0], [1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 0, 1.]])


# Slot -> the UO fit script's kind of garment: how close it sits and how finely it is split.
CONFORM = {'Shirt': 'shirt', 'Pants': 'pants', 'Shoes': 'boots', 'Gloves': 'gloves', 'InnerTorso': 'plate', 'InnerLegs': 'legs', 'Arms': 'arms', 'Neck': 'neck', 'Helm': 'helm', 'Hair': 'hair', 'FacialHair': 'beard',
           'Waist': 'waist', 'MiddleTorso': 'robe', 'OuterTorso': 'robe', 'OuterLegs': 'skirt', 'Cloak': 'cloak'}


# The UO body is thicker than the client's 3D bodies at the same joints: ratio of the median distance from bone to skin,
# measured on h_male_lod2 / h_female_lod2 against UO_Body. Head and feet differ in size instead (BONES: scale, offset).
GIRTH = {'male': {'thigh': 1.5, 'shin': 1.3, 'upper_arm': 1.5, 'forearm': 1.7, 'pelvis': 1.5, 'spine': 1.35, 'chest': 1.1},
         'female': {'thigh': 1.8, 'shin': 1.5, 'upper_arm': 2.0, 'forearm': 2.1, 'pelvis': 1.5, 'spine': 1.6, 'chest': 1.35}}
HANGING = {'thigh': 1, 'shin': 1, 'pelvis': 1.1, 'spine': 1.1, 'chest': 1.1}     # a cloak only rests on the shoulders


def _bones():
    def joint(target, end=None, **more): return {'role': 'deform', 'target': target, 'end': end, **more}
    bones = {'Bip01 Pelvis': joint('pelvis', 'Bip01 Spine1', keep_orientation=True), 'Bip01 Spine': joint('spine', 'Bip01 Spine2', keep_orientation=True),
             'Bip01 Spine1': joint('spine', 'Bip01 Spine2', keep_orientation=True), 'Bip01 Spine2': joint('chest', 'Bip01 Neck', keep_orientation=True, scale=1.65, offset=[0, -.02, 0]),
             'Bip01 Neck': joint('neck', 'Bip01 Head', keep_orientation=True), 'Bip01 Head': joint('head', None, keep_orientation=True, scale=1.65, offset=[0, .03, 0])}
    for s in 'LR':
        b = f'Bip01 {s} '
        bones |= {b+'Clavicle': joint('clavicle.'+s, b+'UpperArm', offset=[0, 0, .08]), b+'UpperArm': joint('upper_arm.'+s, b+'Forearm'), b+'Forearm': joint('forearm.'+s, b+'Hand'),
                  b+'Hand': joint('hand.'+s, b+'Finger1', target_end='finger3-1.'+s), b+'Thigh': joint('thigh.'+s, b+'Calf'), b+'Calf': joint('shin.'+s, b+'Foot'),
                  b+'Foot': joint('foot.'+s, None, keep_orientation=True, scale=1.3, offset=[0, .01, .075])}
    return bones


BONES = _bones()


def standard_joints(library, sex):
    """The human rest skeleton, from the client's own body file: garments list only the bones they use."""
    wanted = f'h_{sex or "male"}_lod2.grn'
    path = next((p for p in library.root.rglob('*') if p.name.lower() == wanted), None)
    if path is None: raise ValueError(f'{wanted} is missing from the folder. It holds the skeleton that clothing is fitted with; add it to Humans.')
    model = granny.read(path)
    return [(b.name, model.bones[b.parent].name if b.parent >= 0 else '', b.world) for b in model.bones]


def convert(library, entry, folder, dye=None):
    """The item as GLB under `folder`, named by everything that shapes it. Returns (path, reused)."""
    source, texture = library.path(entry), library.texture(entry)
    sha = hashlib.sha256(f'{CONVERTER}|{entry["held"]}|{dye or ""}|'.encode()+source.read_bytes()+(texture.read_bytes() if texture else b'')).hexdigest()
    target = Path(folder)/f'{entry["id"]}-{sha[:12]}.glb'
    if target.is_file(): return target, True
    turn = None if not entry['held'] else SHIELD if entry['held'] == 'shield' else WEAPON
    extra = standard_joints(library, entry['sex']) if entry['kind'] == 'clothing' else ()
    raw = glb.write(granny.read(source), texture, dye=dye, turn=turn, extra_bones=extra)
    target.parent.mkdir(parents=True, exist_ok=True); part = target.with_suffix('.part'); part.write_bytes(raw); part.replace(target)
    return target, False


def part_for(entry, slot=None):
    """Mapping entry for one item. Clothing goes through the bone map; held items are placed by the UO model."""
    slot = slot or entry['slot']
    if not slot: raise ValueError('Choose a slot for this item first.')
    held = entry['held']
    if slot in outfit.HELD:
        if held is None: raise ValueError('This item has no hand position, so it cannot be held.')
        return {**outfit.new_part(entry['id'], slot, held), **({} if held == 'shield' else {'outline': .85})}
    if held: raise ValueError(f'{entry["title"]} is held in a hand; it does not fit the {slot} slot.')
    part = {**outfit.new_part(entry['id'], slot), 'space': 'source'}; part.pop('surface_clearance', None)
    if slot in CONFORM: part['conform'] = CONFORM[slot]
    part['girth'] = HANGING if slot == 'Cloak' else GIRTH[entry['sex'] or 'male']
    return part


def mapping(parts):
    return {'schema': 'spritemotion.asset-pack', 'schema_version': 1, 'id': 'wardrobe', 'title': 'Wardrobe', 'game': 'ultima-online', 'target_rig': 'uo-model3d-v13',
            'source': {'env': 'SPRITEMOTION_GRANNY_MODELS', 'license': 'Local game data of the user; never redistributed'},
            'fit': {'scale_clamp': [.6, 1.6], 'missing_end_offset': [0, 0, .08], 'unmapped': 'nearest_mapped_ancestor'},
            'bones': BONES, 'parts': parts}
