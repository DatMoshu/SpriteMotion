"""Blender side of `run.py preview`: items on the posed body, enlarged and with real depth, in seconds (no sprite build).

Same import, placement, fit and binding as a build. The renderer's per-frame passes (leg push of robes, cloak swing,
body masking) are not run, so a bare thigh through a robe here is expected; torn or misplaced pieces are not.
"""
import json
import math
import os
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'tools/uo-content'), str(ROOT/'tools/fit-lab')]
import pack_fit
from fit_runtime import transform
from fit_rules import resolve

spec = json.loads(Path(sys.argv[sys.argv.index('--')+1]).read_text(encoding='utf-8'))
backend = Path(spec['backend'])
bpy.ops.wm.open_mainfile(filepath=str(backend/'model/UO_Body_0x190.blend'), load_ui=False, use_scripts=False)
rig, body, scene, camera = bpy.data.objects['UO_Rig'], bpy.data.objects['UO_Body'], bpy.context.scene, bpy.data.objects['UO_Camera']
for ob in list(bpy.data.objects):
    if ob not in (rig, body, camera): bpy.data.objects.remove(ob, do_unlink=True)
rig.animation_data.action = None; rig['uo_direction'] = 0; rig.data.pose_position = 'REST'; bpy.context.view_layer.update()
pack = pack_fit.load_pack(spec['mapping']); report = {}
for item in spec['items']:
    part = next(p for p in pack['parts'] if p['code'] == item['part'])
    objects = pack_fit.import_fitted({'source_files': item['files'], 'palette': item.get('palette'), 'pack_part': item['part']}, rig, pack, body)
    if part.get('conform'): pack_fit.conform(objects, part)
    if part.get('place') == 'canonical': pack_fit.place_canonical(objects, part)
    fit = resolve(spec['adjustments'], part, item)
    corners = np.array([tuple(o.matrix_world @ Vector(c)) for o in objects for c in o.bound_box])
    move = transform(fit, Vector((corners.min(0)+corners.max(0))/2))
    for o in objects: o.matrix_world = move @ o.matrix_world
    bpy.context.view_layer.update()
    corners = np.array([tuple(o.matrix_world @ Vector(c)) for o in objects for c in o.bound_box])
    report[item['id']] = {'low': corners.min(0).round(3).tolist(), 'high': corners.max(0).round(3).tolist(), 'vertices': sum(len(o.data.vertices) for o in objects)}
    if fit['bind'] == 'canonical' or part.get('space') == 'target': pack_fit.bind_canonical(objects, part, backend)
    else: pack_fit.bind(objects, rig, fit['bind'] == 'rigid')
    for o in objects:
        for slot in o.material_slots:
            shader = next((n for n in slot.material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None) if slot.material and slot.material.use_nodes else None
            if shader and not shader.inputs['Base Color'].is_linked: slot.material.diffuse_color = shader.inputs['Base Color'].default_value
skin = bpy.data.materials.new('Preview skin'); skin.diffuse_color = (.62, .36, .22, 1); body.data.materials.clear(); body.data.materials.append(skin)
scene.render.engine = 'BLENDER_WORKBENCH'; shade = scene.display.shading; shade.light = 'STUDIO'; shade.show_cavity = True
shade.color_type = 'TEXTURE' if any(n.type == 'TEX_IMAGE' for m in bpy.data.materials if m.use_nodes and m.users for n in m.node_tree.nodes) else 'MATERIAL'
scene.view_settings.view_transform = 'Standard'; scene.render.film_transparent = True
size, close = spec['size'], spec['close']; turn = camera.matrix_world.to_3x3()
camera.data.shift_x = camera.data.shift_y = 0; camera.data.ortho_scale = .75 if close else 2.3; scene.camera = camera
scene.render.resolution_x = scene.render.resolution_y = size; scene.render.resolution_percentage = 100
actions = {int(a['uo_action']): a for a in bpy.data.actions if 'uo_action' in a}
rows, sheet, temporary = len(spec['poses']), None, spec['out']+'.cell.png'
sheet = np.zeros((size*rows, size*5, 4), np.float32); sheet[:] = (.118, .129, .157, 1)
for r, (action, frame) in enumerate(spec['poses']):
    rig.data.pose_position = 'REST' if action < 0 else 'POSE'
    if action >= 0: rig.animation_data.action = actions[action]
    scene.frame_set(1+3*frame)
    for d in range(5):
        rig['uo_direction'] = d; rig.update_tag(); bpy.context.view_layer.update()
        target = (rig.matrix_world @ rig.pose.bones[close or 'pelvis'].matrix).translation
        camera.matrix_world = Matrix.Translation(target+turn @ Vector((0, 0, 8))) @ turn.to_4x4()
        bpy.context.view_layer.update(); scene.render.filepath = temporary; bpy.ops.render.render(write_still=True)
        image = bpy.data.images.load(temporary, check_existing=False); px = np.empty(size*size*4, np.float32); image.pixels.foreach_get(px); bpy.data.images.remove(image)
        px = px.reshape(size, size, 4); y = (rows-1-r)*size; cell = sheet[y:y+size, d*size:(d+1)*size]; a = px[..., 3:]
        cell[..., :3] = px[..., :3]*a+cell[..., :3]*(1-a)
image = bpy.data.images.new('sheet', sheet.shape[1], sheet.shape[0], alpha=True); image.pixels.foreach_set(sheet.ravel())
image.filepath_raw = spec['out']; image.file_format = 'PNG'; image.save(); os.remove(temporary)
Path(spec['out']+'.json').write_text(json.dumps(report), encoding='utf-8')
