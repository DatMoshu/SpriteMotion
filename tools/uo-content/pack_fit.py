"""Asset-pack rest-pose adapter, driven by a spritemotion.asset-pack mapping. Runs inside Blender, never edits sources.

The mapping's aligned bones (those with an 'end') carry the fit: each chain is rotated onto its target-rig bone and
scaled to its length; keep_orientation bones (spine, head) are only moved. Every other bone, including a part's
dynamic bones, follows its nearest aligned ancestor. Format: docs/asset-packs.md.
"""
import ast
import json
from pathlib import Path
import bpy
from mathutils import Matrix, Vector


def load_pack(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def source_world(ob):
    """An imported object's world matrix, rebuilt from its parent chain. The FBX importer can leave `matrix_world`
    at identity (the Elven Warriors hair, in centimetres) while the parent armature carries the 0.01 unit scale."""
    if ob.parent is None:
        return ob.matrix_basis.copy()
    return source_world(ob.parent) @ ob.matrix_parent_inverse @ ob.matrix_basis


def import_target_space(filename):
    """Meshes modelled directly on the target rig's rest pose (Blender metres, Z up, facing -Y): flattened to world
    space with no skeleton. Any armature in the file is ignored; the canonical binder supplies the weights."""
    before = set(bpy.data.objects)
    if Path(filename).suffix.lower() in ('.glb', '.gltf'):
        bpy.ops.import_scene.gltf(filepath=filename)
    else:
        bpy.ops.import_scene.fbx(filepath=filename)
    imported = set(bpy.data.objects)-before
    shapes = {p.custom_shape for o in imported if o.type == 'ARMATURE' for p in o.pose.bones if p.custom_shape is not None}
    result = []
    for ob in [o for o in imported if o.type == 'MESH' and o not in shapes]:
        if ob.data.shape_keys: ob.shape_key_clear()
        world = source_world(ob)
        for v in ob.data.vertices: v.co = world@v.co
        ob.parent = None; ob.matrix_parent_inverse = Matrix.Identity(4); ob.matrix_world = Matrix.Identity(4)
        ob.modifiers.clear(); ob.vertex_groups.clear()
        result.append(ob)
    for ob in imported:
        if ob not in result: bpy.data.objects.remove(ob, do_unlink=True)
    if not result: raise ValueError(f'No mesh found in {Path(filename).name}.')
    if len(result) > 1:
        # One item, one mesh: the model's placement and cloth scripts measure each object separately, so a blade and
        # its guard (or a cloak and its clasp) would otherwise be placed and swung apart.
        _select(result); bpy.ops.object.join(); result = [bpy.context.view_layer.objects.active]
    return result


def import_fitted(spec, rig, pack, body=None):
    part = next((p for p in pack.get('parts', []) if p['code'] == spec.get('pack_part')), {})
    if part.get('space') == 'target':
        result = [ob for filename in spec['source_files'] for ob in import_target_space(filename)]
        if part.get('surface_clearance') is not None:
            if body is None: raise ValueError('surface_clearance requires a rest-pose body mesh')
            clear_surface(result, body, rig, part['surface_clearance'])
        return result
    bones = pack['bones']
    aligned = {name: b for name, b in bones.items() if 'end' in b}
    mapping = {name: b['target'] for name, b in aligned.items()}
    keep = {name for name, b in aligned.items() if b.get('keep_orientation')}
    fit = pack.get('fit', {})
    low, high = fit.get('scale_clamp', [.5, 1.8])
    missing_end = Vector(fit.get('missing_end_offset', [0, -.07, 0]))
    result = []
    for filename in spec['source_files']:
        before = set(bpy.data.objects)
        if Path(filename).suffix.lower() in ('.glb', '.gltf'):
            bpy.ops.import_scene.gltf(filepath=filename)
        else:
            bpy.ops.import_scene.fbx(filepath=filename)
        imported = set(bpy.data.objects)-before
        arm = next(o for o in imported if o.type == 'ARMATURE')
        arm.data.pose_position = 'REST'

        def resolve(name):
            bone = arm.data.bones.get(name)
            while bone and bone.name not in mapping: bone = bone.parent
            return bone.name if bone else pack.get('root_bone', next(iter(mapping)))
        transforms = {}
        for source, target in mapping.items():
            if source not in arm.data.bones: continue
            start = arm.matrix_world@arm.data.bones[source].head_local
            endname = aligned[source]['end']
            endpoint = (arm.matrix_world@arm.data.bones[endname].head_local) if endname and endname in arm.data.bones else start+missing_end
            if not endname and aligned[source].get('end_from_parent'):
                parent = arm.data.bones[source].parent
                if parent is None:
                    raise ValueError(f'{source}: end_from_parent requires a parent joint')
                endpoint = start + (start - arm.matrix_world @ parent.head_local)
            dest = rig.data.bones[target]
            target_end = aligned[source].get('target_end')
            finish = rig.data.bones[target_end].head_local if target_end else dest.tail_local
            a = endpoint-start; b = finish-dest.head_local
            if a.length < 1e-8 or b.length < 1e-8:
                raise ValueError(f'{source}: aligned chain has zero length')
            # Keep torso/head vertical orientation; FBX bone roll is unrelated to anatomy.
            if source in keep:
                rotation = Matrix.Identity(4); scale = 1.0
            else:
                rotation = a.rotation_difference(b).to_matrix().to_4x4()
                scale = max(low, min(high, b.length/a.length))
            scale *= aligned[source].get('scale', 1)
            # Bodies with the same joints can still differ in build: `girth` widens a garment across the bone only.
            girth = part.get('girth', {}).get(target.split('.')[0], scale)
            across = Vector((0, 0, 1)) if source in keep else b.normalized()
            size = Matrix.Scale(girth, 4)@Matrix.Scale(scale/girth, 4, across)
            place = Matrix.Translation(dest.head_local+Vector(aligned[source].get('offset', (0, 0, 0))))
            transforms[source] = place@size@rotation@Matrix.Translation(-start)
        # glTF creates mesh objects used only as bone display shapes; they are not equipment.
        bone_shapes = {p.custom_shape for p in arm.pose.bones if p.custom_shape is not None}
        for ob in [o for o in imported if o.type == 'MESH' and o not in bone_shapes]:
            # The base shape is the input; source morphs use the old coordinate system.
            if ob.data.shape_keys: ob.shape_key_clear()
            world = source_world(ob)
            groups = {g.index: resolve(g.name) for g in ob.vertex_groups}
            weights = []
            for v in ob.data.vertices:
                w = {}
                for g in v.groups:
                    key = groups[g.group]; w[key] = w.get(key, 0)+g.weight
                total = sum(w.values())
                if total <= 0: raise ValueError(f'Unweighted {pack["id"]} vertex: {ob.name}')
                point = world@v.co
                v.co = sum((transforms[k]@point*(x/total) for k, x in w.items()), Vector())
                merged = {}
                for k, x in w.items(): merged[mapping[k]] = merged.get(mapping[k], 0)+x/total
                weights.append(merged)
            ob.parent = None; ob.matrix_parent_inverse = Matrix.Identity(4); ob.matrix_world = Matrix.Identity(4)
            ob.modifiers.clear(); ob.vertex_groups.clear()
            for name in sorted({n for w in weights for n in w}): ob.vertex_groups.new(name=name)
            for i, w in enumerate(weights):
                for name, value in w.items(): ob.vertex_groups[name].add([i], value, 'REPLACE')
            if spec.get('palette'):
                # Source UVs index the pack's palette texture; pack it into the editable scene.
                mat = bpy.data.materials.new(f'{pack["title"]} palette'); mat.use_nodes = True
                nt = mat.node_tree; tex = nt.nodes.new('ShaderNodeTexImage')
                tex.image = bpy.data.images.load(spec['palette'], check_existing=True); tex.image.pack(); tex.interpolation = 'Closest'
                principled = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
                nt.links.new(tex.outputs['Color'], principled.inputs['Base Color'])
                ob.data.materials.clear(); ob.data.materials.append(mat)
            result.append(ob)
        for ob in imported:
            if ob not in result: bpy.data.objects.remove(ob, do_unlink=True)
    # FBXs keep stale author-machine texture references; the packed palette replaces them.
    for image in list(bpy.data.images):
        if image.source == 'FILE' and not image.packed_file and image.filepath and not Path(bpy.path.abspath(image.filepath)).exists():
            bpy.data.images.remove(image)
    if part.get('surface_clearance') is not None:
        if body is None:
            raise ValueError('surface_clearance requires a rest-pose body mesh')
        clear_surface(result, body, rig, part['surface_clearance'])
    return result


def clear_surface(objects, body, rig, clearance):
    """Project nearby penetrations onto the unposed body, in target-rig coordinates."""
    from mathutils.bvhtree import BVHTree
    transform = rig.matrix_world.inverted() @ body.matrix_world
    points = [transform @ v.co for v in body.data.vertices]
    tree = BVHTree.FromPolygons(points, [list(p.vertices) for p in body.data.polygons])
    for ob in objects:
        for vertex in ob.data.vertices:
            hit, normal, _, distance = tree.find_nearest(vertex.co)
            if hit is not None and distance <= .05 and (vertex.co - hit).dot(normal) < clearance:
                vertex.co = hit + normal * clearance
        ob.data.update()


def conform(objects, part):
    """Close-fitting garments made for another body: split long faces, then let UO_Model3D's fit script move whole areas
    out of the skin and draw in what stands off too far. Folds keep their shape, unlike `clear_surface`, which moves
    single vertices. `part['conform']` is the script's kind of garment (shirt, pants, boots, plate, ...)."""
    for name, settings in (('uo_densify_item.py', {'KIND': part['conform']}), ('uo_fit_item.py', {'KIND': part['conform'], 'MATCH_ARMS': False})):
        if name not in bpy.data.texts: raise ValueError(f'The installed UO model has no {name}; run pipeline.py setup again.')
        _select(objects); run_script(bpy.data.texts[name].as_string(), name, settings)


def run_script(source, name, overrides):
    """Run one of the model's own scripts with its top-level settings replaced structurally; the text is never edited."""
    tree = ast.parse(source)
    left = dict(overrides)
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) \
                and node.targets[0].id in left:
            node.value = ast.parse(repr(left.pop(node.targets[0].id)), mode='eval').body
    if left: raise ValueError(f'{name} no longer has the settings {sorted(left)}')
    exec(compile(ast.fix_missing_locations(tree), name, 'exec'), {'__name__': '__main__', '__file__': name})


def _select(objects):
    bpy.ops.object.select_all(action='DESELECT')
    for o in objects: o.hide_set(False); o.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]


# studio part -> PART of the model's uo_bind_item.py where the names differ.
CANONICAL_PART = {'helm': 'hat', 'quiver': 'quiver'}


def canonical_part(part):
    """The model's binder PART for a mapping part: `bind_part`, else its studio part."""
    return part.get('bind_part') or CANONICAL_PART.get(part['studio_part'], part['studio_part'])


def bind_canonical(objects, part, backend):
    """Bind with UO_Model3D's own binder: weights from the skin under each vertex, hair/hats rigid on the head, cloaks
    and robes marked for the renderer's cloth motion, weapons and shields on their calibrated bones."""
    path = Path(backend)/'pipeline/uo_bind_item.py'
    _select(objects)
    run_script(path.read_text(encoding='utf-8'), str(path), {'PART': canonical_part(part)})


def place_canonical(objects, part):
    """Put a held item (modelled upright: shaft along +Z, shield face toward -Y) in the hand with the model's calibration."""
    name = canonical_part(part)
    if name == 'shield': script, settings = 'uo_place_shield.py', {}
    elif name in ('weapon1h', 'axe2h', 'polearm', 'bow'): script, settings = 'uo_place_weapon.py', {'PART': name}
    else: raise ValueError(f"place: canonical needs a shield, weapon1h, axe2h, polearm or bow part, not {name!r}")
    if script not in bpy.data.texts: raise ValueError(f'The installed UO model has no {script}; run pipeline.py setup again.')
    _select(objects)
    run_script(bpy.data.texts[script].as_string(), script, settings)
    bpy.context.view_layer.update()


def bind(objects, rig, rigid=False):
    if rigid:
        for o in objects:
            totals = {g.index: 0. for g in o.vertex_groups}
            for v in o.data.vertices:
                for g in v.groups: totals[g.group] += g.weight
            anchor = o.vertex_groups[max(totals, key=totals.get)].name
            o.vertex_groups.clear()
            o.vertex_groups.new(name=anchor).add(list(range(len(o.data.vertices))), 1., 'REPLACE')
        # Independent helper bones copy position/rotation only: animated source scale cannot deform metal.
        names = {g.name for o in objects for g in o.vertex_groups}
        bpy.ops.object.select_all(action='DESELECT'); rig.hide_set(False); rig.select_set(True); bpy.context.view_layer.objects.active = rig
        bpy.ops.object.mode_set(mode='EDIT')
        for name in names:
            b = rig.data.edit_bones.new('rigid_'+name); b.matrix = rig.data.edit_bones[name].matrix.copy(); b.length = rig.data.edit_bones[name].length
        bpy.ops.object.mode_set(mode='OBJECT')
        for name in names:
            pb = rig.pose.bones['rigid_'+name]
            for kind in ('COPY_LOCATION', 'COPY_ROTATION'):
                c = pb.constraints.new(kind); c.target = rig; c.subtarget = name; c.target_space = 'POSE'; c.owner_space = 'POSE'
        for o in objects:
            for g in o.vertex_groups: g.name = 'rigid_'+g.name
    for o in objects:
        o.parent = rig; o.matrix_parent_inverse = Matrix.Identity(4); mod = o.modifiers.new('UO equipment animation', 'ARMATURE'); mod.object = rig


def hide_body_under(body, objects, outward=.02, inward=.01):
    """CC4-style hide-under-clothes: delete body faces whose centre, cast along its normal from `inward` inside,
    reaches an item within inward+outward metres (rest pose). Same rule as the fit lab. Returns the face count."""
    import bmesh
    from mathutils.bvhtree import BVHTree
    dg = bpy.context.evaluated_depsgraph_get()
    trees = [(BVHTree.FromObject(o, dg), o.matrix_world.inverted()) for o in objects]   # trees are object-local
    bm = bmesh.new(); bm.from_mesh(body.data)
    M = body.matrix_world; N = M.to_3x3().inverted().transposed()
    doomed = []
    for f in bm.faces:
        c = M @ f.calc_center_median(); n = (N @ f.normal).normalized()
        start = c - n*inward
        if any(t.ray_cast(inv @ start, (inv.to_3x3() @ n).normalized(), inward+outward)[0] is not None for t, inv in trees):
            doomed.append(f)
    bmesh.ops.delete(bm, geom=doomed, context='FACES_ONLY')
    bm.to_mesh(body.data); bm.free(); body.data.update()
    return len(doomed)
