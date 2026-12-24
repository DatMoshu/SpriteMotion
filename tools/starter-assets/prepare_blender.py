"""Rebuild the hood and jewellery from Quaternius sources, never the UO model. author_traveller.py makes every other piece.

blender -b --factory-startup --python prepare_blender.py -- <extracted-standard-pack> <output>
Original supplement geometry is dedicated to CC0-1.0; see supplement-license.txt.
"""
import hashlib
import json
import math
from pathlib import Path
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

SOURCE, OUT = map(Path, sys.argv[sys.argv.index('--') + 1:])
OUT.mkdir(parents=True, exist_ok=True)
ROOT = Path(__file__).resolve().parents[2]
FBX = SOURCE / 'Exports/FBX (Unity)/Modular Parts'
COLORS = {'leather': (.25,.12,.045,1), 'cloth': (.08,.23,.28,1),
          'metal': (.48,.55,.59,1), 'gold': (.85,.56,.12,1), 'hair': (.12,.055,.025,1)}


def material(name):
    mat = bpy.data.materials.get('Starter '+name) or bpy.data.materials.new('Starter '+name)
    mat.diffuse_color = COLORS[name]
    mat.use_nodes = True
    mat.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value = COLORS[name]
    return mat


def base(filename='Male_Ranger_Arms.fbx'):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str((FBX/filename).resolve()))
    rig = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
    rig.animation_data_clear()
    rig.data.pose_position = 'REST'
    for o in list(bpy.data.objects):
        if o.type == 'MESH':
            # These source parts include exposed skin; remove it from equipment assets.
            bm = bmesh.new(); bm.from_mesh(o.data)
            remove = [f for f in bm.faces if 'Regular' in o.data.materials[f.material_index].name]
            bmesh.ops.delete(bm, geom=remove, context='FACES')
            loose = [v for v in bm.verts if not v.link_faces]
            bmesh.ops.delete(bm, geom=loose, context='VERTS')
            bm.to_mesh(o.data); bm.free()
            if not o.data.polygons:
                bpy.data.objects.remove(o, do_unlink=True)
                continue
            for mat in o.data.materials:
                if not mat or not mat.use_nodes: continue
                for node in mat.node_tree.nodes:
                    if node.type == 'TEX_IMAGE' and node.image:
                        name = Path(node.image.filepath.replace('\\','/')).name
                        matches = list(SOURCE.rglob(name))
                        if matches:
                            node.image.filepath = str(matches[0].resolve()); node.image.reload(); node.image.pack()
    return rig


def head(rig, name):
    return rig.matrix_world @ rig.data.bones[name].head_local


def finish_object(o, rig, bone, color):
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    o.vertex_groups.new(name=bone).add(list(range(len(o.data.vertices))),1,'REPLACE')
    o.parent = rig
    o.matrix_parent_inverse = rig.matrix_world.inverted()
    mod = o.modifiers.new('Source rig','ARMATURE'); mod.object = rig
    o.data.materials.append(material(color))
    return o


def sphere(rig, bone, center, size, color='leather'):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=6, location=center)
    o=bpy.context.object; o.scale=size
    return finish_object(o,rig,bone,color)


def torus(rig,bone,center,radius,thickness,color='gold',scale=(1,1,1),rotation=(0,0,0)):
    bpy.ops.mesh.primitive_torus_add(major_segments=24,minor_segments=8,location=center,
                                  major_radius=radius,minor_radius=thickness,rotation=rotation)
    o=bpy.context.object;o.scale=scale
    return finish_object(o,rig,bone,color)


def supplement(name, rig):
    for o in list(bpy.data.objects):
        if o.type=='MESH':bpy.data.objects.remove(o,do_unlink=True)
    h=head(rig,'Head');n=head(rig,'neck_01')
    if name=='ring':torus(rig,'hand_l',head(rig,'index_01_l'),.013,.004)
    elif name=='bracelet':torus(rig,'hand_l',head(rig,'hand_l'),.038,.009,rotation=(0,math.pi/2,0))
    elif name=='earrings':
        for x in (-.12,.12):torus(rig,'Head',h+Vector((x,0,.03)),.026,.006,rotation=(math.pi/2,0,0))
    elif name=='talisman':
        c=head(rig,'spine_03')+Vector((0,.16,.035))
        sphere(rig,'spine_03',c,(.035,.012,.05),'gold')
        torus(rig,'neck_01',n+Vector((0,0,-.015)),.11,.005,scale=(1,1,1))


files=json.loads((OUT/'sources.json').read_text()) if (OUT/'sources.json').is_file() else {}
source_choices={'hood':'Male_Ranger_Head_Hood'}
originals=['ring','bracelet','earrings','talisman']
bones=None
for name in [*source_choices,*originals]:
    source=source_choices.get(name,'Male_Ranger_Arms')+'.fbx'
    rig=base(source)
    if name in originals:supplement(name,rig)
    if bones is None:
        bones={b.name:{'parent':b.parent.name if b.parent else None} for b in rig.data.bones}
    # CC0 authoring rig faces +Y; canonical fitting space faces -Y.
    rig.matrix_world=Matrix.Rotation(math.pi,4,'Z')@rig.matrix_world
    bpy.context.view_layer.update()
    bpy.ops.object.select_all(action='SELECT')
    target=OUT/(name+'.glb')
    bpy.ops.export_scene.gltf(filepath=str(target.resolve()),export_format='GLB',export_animations=False,
                              export_skins=True,export_def_bones=False,export_apply=False)
    files[target.name]={'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
                       'source':('Original primitive geometry; CC0 Quaternius rig' if name in originals else source),
                       'source_sha256':hashlib.sha256((FBX/source).read_bytes()).hexdigest()}
(OUT/'source-bones.json').write_text(json.dumps(bones,indent=2)+'\n')
(OUT/'sources.json').write_text(json.dumps(files,indent=2)+'\n')
