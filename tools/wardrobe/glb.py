"""Write a Granny model, optionally with motions, as one self-contained GLB (glTF 2.0, Y up)."""
import io
import json
import struct

import numpy as np

from spritemotion import granny

UP = np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, -1, 0, 0], [0, 0, 0, 1.]])         # Z up -> Y up


class _Buffer:
    def __init__(self): self.data, self.views, self.accessors = bytearray(), [], []

    def view(self, raw):
        self.data += b'\0'*(-len(self.data) % 4); self.views.append({'buffer': 0, 'byteOffset': len(self.data), 'byteLength': len(raw)}); self.data += raw
        return len(self.views)-1

    def add(self, values, kind, dtype='<f4', bounds=False):
        values = np.ascontiguousarray(values, dtype); component = {'<f4': 5126, '<u4': 5125, '<u2': 5123}[dtype]
        entry = {'bufferView': self.view(values.tobytes()), 'componentType': component, 'count': len(values), 'type': kind}
        if bounds: v = values.reshape(len(values), -1); entry.update(min=v.min(0).tolist(), max=v.max(0).tolist())
        self.accessors.append(entry); return len(self.accessors)-1


def quaternion(m):
    m = m/np.linalg.norm(m, axis=0); t = np.trace(m)
    if t > 0:
        s = np.sqrt(t+1)*2; q = [(m[2, 1]-m[1, 2])/s, (m[0, 2]-m[2, 0])/s, (m[1, 0]-m[0, 1])/s, s/4]
    else:
        i = int(np.argmax(np.diag(m))); j, k = (i+1) % 3, (i+2) % 3; s = np.sqrt(max(1+m[i, i]-m[j, j]-m[k, k], 1e-12))*2; q = [0, 0, 0, (m[k, j]-m[j, k])/s]
        q[i], q[j], q[k] = s/4, (m[j, i]+m[i, j])/s, (m[k, i]+m[i, k])/s
    return np.array(q)/np.linalg.norm(q)


def png(texture, dye=None):
    """The texture as PNG. A dye multiplies it, as the client's hues colour its grey textures."""
    from PIL import Image
    image = Image.open(texture)
    image = image.convert('RGBA' if 'A' in image.getbands() else 'RGB')
    cut = image.mode == 'RGBA' and image.getchannel('A').getextrema()[0] < 128 and image.getchannel('A').getextrema()[1] > 127
    if not cut: image = image.convert('RGB')
    if dye:
        px = np.asarray(image).astype(float); px[..., :3] *= np.array([int(dye[i:i+2], 16) for i in (1, 3, 5)])/255
        image = Image.fromarray(px.astype(np.uint8), image.mode)
    out = io.BytesIO(); image.save(out, 'PNG'); return out.getvalue(), cut


def write(model, texture=None, motions=(), dye=None, turn=None, extra_bones=()):
    """GLB bytes. `motions`: (name, Model with tracks); tracks are matched to bones by name. `turn`: 4x4 applied to a
    held item so it stands upright. `extra_bones`: (name, parent name, world) of standard joints the file left out."""
    out = _Buffer(); up = UP if turn is None else UP@turn
    names = [b.name for b in model.bones]; parents = [b.parent for b in model.bones]; worlds = [b.world for b in model.bones]
    for name, parent, world in extra_bones:
        if name not in names and parent in names: parents.append(names.index(parent)); names.append(name); worlds.append(world)
    if not names: names, parents, worlds = ['root'], [-1], [np.eye(4)]
    worlds = [up@w for w in worlds]; nodes = []
    for i, name in enumerate(names):
        local = worlds[i] if parents[i] < 0 else np.linalg.inv(worlds[parents[i]])@worlds[i]
        node = {'name': name, 'translation': local[:3, 3].tolist(), 'rotation': quaternion(local[:3, :3]).tolist()}
        children = [j for j, p in enumerate(parents) if p == i]
        if children: node['children'] = children
        nodes.append(node)
    doc = {'asset': {'version': '2.0', 'generator': 'SpriteMotion'}, 'scene': 0}
    material = {'name': 'Granny', 'doubleSided': True, 'pbrMetallicRoughness': {'metallicFactor': 0, 'roughnessFactor': .9}}
    if texture:
        raw, cut = png(texture, dye); doc['images'] = [{'bufferView': out.view(raw), 'mimeType': 'image/png'}]
        doc['samplers'] = [{'magFilter': 9729, 'minFilter': 9987}]; doc['textures'] = [{'source': 0, 'sampler': 0}]
        material['pbrMetallicRoughness']['baseColorTexture'] = {'index': 0}
        if cut: material.update(alphaMode='MASK', alphaCutoff=.5)
    else: material['pbrMetallicRoughness']['baseColorFactor'] = [*((int((dye or '#a8a49c')[i:i+2], 16)/255)**2.2 for i in (1, 3, 5)), 1]
    primitives = []
    for mesh in model.meshes:
        corner = mesh.face_texcoords if len(mesh.face_texcoords) else np.zeros_like(mesh.faces)
        pairs, index = np.unique(np.stack([mesh.faces.ravel(), corner.ravel()], 1), axis=0, return_inverse=True); index = index.reshape(-1, 3)
        points = (up[:3, :3]@mesh.points.T).T+up[:3, 3]
        area = np.cross(points[mesh.faces[:, 1]]-points[mesh.faces[:, 0]], points[mesh.faces[:, 2]]-points[mesh.faces[:, 0]])
        normal = np.zeros_like(points)
        for k in range(3): np.add.at(normal, mesh.faces[:, k], area)
        normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12); normal[np.linalg.norm(normal, axis=1) < .5] = (0, 1, 0)
        joint = np.zeros((len(points), 4), int); weight = np.zeros((len(points), 4))
        if len(mesh.weights):
            order = np.lexsort((-mesh.weights, mesh.vertices)); v = mesh.vertices[order]; first = np.r_[True, v[1:] != v[:-1]]
            rank = np.arange(len(v))-np.maximum.accumulate(np.where(first, np.arange(len(v)), 0)); keep = rank < 4
            joint[v[keep], rank[keep]] = mesh.bones[order][keep]; weight[v[keep], rank[keep]] = mesh.weights[order][keep]
        loose = weight.sum(1) <= 0; weight[loose, 0] = 1; joint[loose, 0] = len(model.bones)-1 if model.bones else 0
        weight /= weight.sum(1, keepdims=True); at = pairs[:, 0]
        attributes = {'POSITION': out.add(points[at], 'VEC3', bounds=True), 'NORMAL': out.add(normal[at], 'VEC3'),
                      'JOINTS_0': out.add(joint[at], 'VEC4', '<u2'), 'WEIGHTS_0': out.add(weight[at], 'VEC4')}
        if len(mesh.face_texcoords): attributes['TEXCOORD_0'] = out.add(mesh.texcoords[pairs[:, 1]], 'VEC2')
        primitives.append({'attributes': attributes, 'indices': out.add(index.ravel(), 'SCALAR', '<u4'), 'material': 0})
    bind = np.stack([np.linalg.inv(w).T.ravel() for w in worlds])
    doc['skins'] = [{'joints': list(range(len(names))), 'inverseBindMatrices': out.add(bind, 'MAT4')}]
    roots = [i for i, p in enumerate(parents) if p < 0]
    if primitives:
        doc['meshes'] = [{'name': model.path.stem, 'primitives': primitives}]; doc['materials'] = [material]
        nodes.append({'name': model.path.stem+' mesh', 'mesh': 0, 'skin': 0}); roots.append(len(nodes)-1)
    doc['animations'] = [a for a in (_animation(out, name, motion, names, parents, up) for name, motion in motions) if a]
    if not doc['animations']: del doc['animations']
    doc.update(nodes=nodes, scenes=[{'nodes': roots}], bufferViews=out.views, accessors=out.accessors, buffers=[{'byteLength': len(out.data)+(-len(out.data) % 4)}])
    text = json.dumps(doc, separators=(',', ':')).encode(); text += b' '*(-len(text) % 4); raw = bytes(out.data)+b'\0'*(-len(out.data) % 4)
    return b'glTF'+struct.pack('<2I', 2, 28+len(text)+len(raw))+struct.pack('<2I', len(text), 0x4E4F534A)+text+struct.pack('<2I', len(raw), 0x004E4942)+raw


def _animation(out, name, motion, names, parents, up):
    where = {n.lower(): i for i, n in enumerate(names)}; channels, samplers = [], []
    turn = quaternion(up[:3, :3])

    def add(i, path, times, values):
        times = np.asarray(times, float)
        keep = np.r_[True, np.diff(times) > 1e-6]                                     # glTF wants strictly rising times
        samplers.append({'input': out.add(times[keep], 'SCALAR', bounds=True), 'output': out.add(np.asarray(values)[keep], 'VEC4' if path == 'rotation' else 'VEC3')})
        channels.append({'sampler': len(samplers)-1, 'target': {'node': i, 'path': path}})
    for track in motion.tracks:
        i = where.get(track.bone.lower())
        if i is None: continue
        root = parents[i] < 0
        if len(track.positions): add(i, 'translation', track.position_times, (up[:3, :3]@track.positions.T).T+up[:3, 3] if root else track.positions)
        if len(track.rotations):
            q = track.rotations/np.maximum(np.linalg.norm(track.rotations, axis=1, keepdims=True), 1e-12)
            for k in range(1, len(q)):
                if q[k]@q[k-1] < 0: q[k] = -q[k]
            if root: q = np.array([_times(turn, k) for k in q])
            add(i, 'rotation', track.rotation_times, q)
    return {'name': name, 'channels': channels, 'samplers': samplers} if channels else None


def _times(a, b):
    x1, y1, z1, w1 = a; x2, y2, z2, w2 = b
    return [w1*x2+x1*w2+y1*z2-z1*y2, w1*y2-x1*z2+y1*w2+z1*x2, w1*z2+x1*y2-y1*x2+z1*w2, w1*w2-x1*x2-y1*y2-z1*z2]
