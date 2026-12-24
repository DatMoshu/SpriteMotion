"""Run with Blender --background --factory-startup --python-exit-code 1 --python <this file>.

A garment made for a slimmer body: the bone map's `scale`, `offset` and `girth` size it, then `conform` brings all of it
out of the skin without tearing. Synthetic shapes only; needs the installed UO model.
"""
import importlib.util
from pathlib import Path
import sys
import tempfile

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'tools/uo-content'), str(ROOT/'tools/wardrobe')]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path, submodule_search_locations=[str(path.parent)] if path.name == '__init__.py' else None)
    module = importlib.util.module_from_spec(spec); sys.modules[name] = module; spec.loader.exec_module(module); return module


load('spritemotion', ROOT/'common/__init__.py'); grn = load('grn_writer', ROOT/'tests/fixtures/grn_writer.py')
from spritemotion import granny                                          # noqa: E402
import glb                                                               # noqa: E402
import pack_fit                                                          # noqa: E402

model = load('workpaths_check', ROOT/'common/workpaths.py').backend_home()/'model/UO_Body_0x190.blend'
if not model.is_file():
    print('SKIP: the UO model is not installed'); sys.exit(0)
bpy.ops.wm.open_mainfile(filepath=str(model), load_ui=False, use_scripts=False)
rig, body = bpy.data.objects['UO_Rig'], bpy.data.objects['UO_Body']
rig.animation_data.action = None; rig.driver_remove('rotation_euler', 2); rig.rotation_euler = (0, 0, 0); rig.data.pose_position = 'REST'; bpy.context.view_layer.update()
bones = {'Hips': {'role': 'deform', 'target': 'pelvis', 'end': 'Chest', 'keep_orientation': True}, 'Chest': {'role': 'deform', 'target': 'chest', 'end': None, 'keep_orientation': True, 'scale': 1.5, 'offset': [0, .01, 0]}}
angle = np.linspace(0, 2*np.pi, 13)[:-1]; ring = lambda z: [(.09*np.cos(a), .09*np.sin(a), z) for a in angle]      # a tube far too tight for the UO chest
low, high = ring(1.25), ring(1.4); triangles = []
for i in range(12):
    j = (i+1) % 12; triangles += [((low[i], low[j], high[j]), 1), ((low[i], high[j], high[i]), 1)]
with tempfile.TemporaryDirectory() as folder:
    source = Path(folder)/'tube.glb'
    source.write_bytes(glb.write(granny.read(grn.write(Path(folder)/'tube.grn', [('Hips', -1, (0, 0, .95)), ('Chest', 0, (0, 0, .3))], triangles)), None))

    def fitted(**part):
        pack = {'id': 'check', 'title': 'Check', 'bones': bones, 'parts': [{'code': 'tube', **part}]}
        objects = pack_fit.import_fitted({'source_files': [str(source)], 'pack_part': 'tube'}, rig, pack, body); return objects, np.array([v.co for o in objects for v in o.data.vertices])
    _, plain = fitted(); size = np.ptp(plain, axis=0)
    np.testing.assert_allclose(size, (.18*1.5, .18*1.5, .15*1.5), atol=1e-4, err_msg='scale must act in every axis when no girth is given')
    np.testing.assert_allclose(plain.mean(0)[1], .01, atol=1e-4, err_msg='offset must move the garment')
    objects, wide = fitted(girth={'chest': 1.2}, conform='shirt'); size = np.ptp(wide, axis=0)
    np.testing.assert_allclose(size, (.18*1.2, .18*1.2, .15*1.5), atol=1e-4, err_msg='girth must change the width only')
before = sum(len(o.data.vertices) for o in objects); pack_fit.conform(objects, {'conform': 'shirt'})
tree = BVHTree.FromPolygons([rig.matrix_world.inverted() @ body.matrix_world @ v.co for v in body.data.vertices], [list(p.vertices) for p in body.data.polygons])


def clearance(point): hit, normal, _, _ = tree.find_nearest(point); return (point-hit).dot(normal)


mesh = objects[0].data; near = [clearance(v.co) for v in mesh.vertices]; centres = [clearance(p.center) for p in mesh.polygons]
assert len(mesh.vertices) > 4*before, 'Long faces must be split'
assert min(near) > .010, f'A corner is {min(near)*1000:.1f} mm from the skin'
assert min(centres) > 0, f'Skin cuts through a face by {-min(centres)*1000:.1f} mm'
edges = [(mesh.vertices[a].co-mesh.vertices[b].co).length for a, b in (e.vertices for e in mesh.edges)]; assert max(edges) < .12, 'The garment was torn'
print(f'PASS: scale, offset, girth and conform; closest corner {min(near)*1000:.0f} mm, closest face {min(centres)*1000:.0f} mm, {before} -> {len(mesh.vertices)} vertices')
