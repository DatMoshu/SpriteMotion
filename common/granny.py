"""Read Granny 1 models and motions (.grn), the format of the Ultima Online 3D clients. NumPy only, read-only.

    model = granny.read(path)     # .bones, .meshes, .motion, .texture

A .grn file is a list of root chunks, each with a flat directory of (id, offset, children). Everything here is in the
file's own space: metres, Z up. Quaternions are (x, y, z, w). Matrices act on column vectors: world = parent @ local.
The files are game data: they stay on the user's machine, and nothing read from them belongs in this repository.
"""
from dataclasses import dataclass, field
from pathlib import Path
import struct

import numpy as np

MAGIC = 0xCA5E0000
TEXT, BONE, SKIN, POINTS, TEXCOORDS, FACES = 0x0200, 0x0506, 0x0702, 0x0801, 0x0803, 0x0901
BONE_OBJECT, BONE_LINK, BONE_TIE, FACE_TEXCOORDS, OBJECT, OBJECT_TEXT, TRACK = 0x0B00, 0x0C02, 0x0C0A, 0x0E06, 0x0F00, 0x0F01, 0x1204


class GrannyError(ValueError):
    """The file is not a Granny 1 file, or is damaged. The message is meant for the artist."""


@dataclass
class Bone:
    name: str
    parent: int                    # -1 for the root
    position: np.ndarray
    rotation: np.ndarray
    shear: np.ndarray
    world: np.ndarray = None       # 4x4 rest pose


@dataclass
class Mesh:
    points: np.ndarray             # (n, 3) rest pose
    faces: np.ndarray              # (m, 3) into points
    texcoords: np.ndarray          # (k, 2)
    face_texcoords: np.ndarray     # (m, 3) into texcoords, or empty
    bones: np.ndarray              # (w,) influences: vertex, bone, weight
    vertices: np.ndarray
    weights: np.ndarray


@dataclass
class Track:
    bone: str
    position_times: np.ndarray
    positions: np.ndarray
    rotation_times: np.ndarray
    rotations: np.ndarray


@dataclass
class Model:
    path: Path
    bones: list = field(default_factory=list)
    meshes: list = field(default_factory=list)
    tracks: list = field(default_factory=list)
    texture: str = ''
    warnings: list = field(default_factory=list)

    @property
    def duration(self):
        return max((float(t[-1]) for k in self.tracks for t in (k.position_times, k.rotation_times) if len(t)), default=0.)


def rotation_matrix(q):
    x, y, z, w = np.asarray(q, float)/max(np.linalg.norm(q), 1e-12)
    return np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)], [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)], [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])


def local_matrix(position, rotation, shear=None):
    m = np.eye(4); m[:3, :3] = rotation_matrix(rotation) @ (np.eye(3) if shear is None else shear); m[:3, 3] = position
    return m


def world_matrices(parents, local):
    world = [None]*len(parents)

    def solve(i, chain=()):
        if world[i] is None:
            p = parents[i]
            if i in chain: raise GrannyError('The skeleton loops back on itself.')
            world[i] = local[i] if p < 0 else solve(p, (*chain, i)) @ local[i]
        return world[i]
    return [solve(i) for i in range(len(parents))]


class _Chunks:
    def __init__(self, data):
        self.data = data
        if len(data) < 0x60 or self.uint(0x40) != MAGIC: raise GrannyError('This is not a Granny 1 (.grn) file.')
        found = []
        for i in range(self.uint(0x44)):
            base = self.uint(0x60+20*i+8)
            for k in range(self.uint(base)):
                kind, offset, _ = struct.unpack_from('<3I', data, base+16+12*k)
                found.append((kind & 0xFFFF, base+offset))
        starts = sorted({o for _, o in found}); ends = dict(zip(starts, [*starts[1:], len(data)]))
        self.items = [(kind, o, ends[o]) for kind, o in found if o <= len(data)]

    def uint(self, offset): return struct.unpack_from('<I', self.data, offset)[0]
    def of(self, kind): return [(o, e) for k, o, e in self.items if k == kind]
    def ints(self, offset, count): return np.frombuffer(self.data, '<i4', count, offset)
    def floats(self, offset, count): return np.frombuffer(self.data, '<f4', count, offset).astype(float)


def read(path):
    path = Path(path)
    try: return _read(path, _Chunks(path.read_bytes()))
    except GrannyError: raise
    except (struct.error, ValueError, IndexError) as error: raise GrannyError(f'{path.name} is damaged or cut short ({error}).') from error


def _texts(c):
    blocks = [(o, e) for o, e in c.of(TEXT) if e-o >= 8]
    if not blocks: return []
    o, e = max(blocks, key=lambda b: b[1]-b[0])
    return [t.decode('latin-1') for t in c.data[o+8:min(e, o+8+c.uint(o+4))].split(b'\0')]


def _object_names(c, texts):
    key = texts.index('__ObjectName') if '__ObjectName' in texts else 4
    names = []
    for kind, o, _ in c.items:
        if kind == OBJECT: names.append('')
        elif kind == OBJECT_TEXT and names:
            name, _, value, _ = c.ints(o, 4)
            if name == key and 0 <= value < len(texts): names[-1] = texts[value]
    return names


def _read(path, c):
    texts = _texts(c); objects = _object_names(c, texts); model = Model(path)
    model.texture = next((Path(t.strip().replace('\\', '/')).stem for t in texts if t.strip().lower().endswith(('.tga', '.bmp'))), '')
    held = [int(c.ints(o, 1)[0]) for o, _ in c.of(BONE_OBJECT)]
    links = [int(x) for o, e in c.of(BONE_LINK) for x in c.ints(o, (e-o)//4)]

    def object_name(link):
        k = held[link-1]-1 if 0 < link <= len(held) else -1
        return objects[k] if 0 <= k < len(objects) else ''
    for i, (o, e) in enumerate(c.of(BONE)):
        parent = int(c.ints(o, 1)[0]); v = c.floats(o+4, 16)
        model.bones.append(Bone(object_name(links[i]) if i < len(links) else '', -1 if parent == i or parent < 0 else parent,
                                v[:3], v[3:7], v[7:].reshape(3, 3).T))
    for i, b in enumerate(model.bones): b.name = b.name or f'bone {i}'
    if any(b.parent >= len(model.bones) for b in model.bones): raise GrannyError(f'{path.name}: a bone has no parent.')
    for b, w in zip(model.bones, world_matrices([b.parent for b in model.bones], [local_matrix(b.position, b.rotation, b.shear) for b in model.bones])): b.world = w
    _meshes(c, model)
    names = {link: b.name for link, b in zip(links, model.bones)}
    for o, _ in c.of(TRACK):
        head = c.ints(o, 13); p, r, s = (int(x) for x in head[6:9]); o += 52
        if min(p, r, s) < 0: raise GrannyError(f'{path.name}: a motion track is damaged.')
        tp, tr = c.floats(o, p), c.floats(o+4*p, r); o += 4*(p+r+s)
        model.tracks.append(Track(names.get(int(head[0])) or object_name(int(head[0])), tp, c.floats(o, 3*p).reshape(-1, 3), tr, c.floats(o+12*p, 4*r).reshape(-1, 4)))
    return model


def _meshes(c, model):
    points, faces = c.of(POINTS), c.of(FACES)
    if len(points) != len(faces):                                   # some faces files carry an extra, empty mesh
        points, faces = ([b for b in x if b[1]-b[0] >= 12] for x in (points, faces))
    skins = c.of(SKIN)
    if len(skins) > len(points): skins = [b for b in skins if b[1]-b[0] > 12]
    ties = [int(c.ints(o, 1)[0]) for o, _ in c.of(BONE_TIE)]
    face_uv = [(o, e, c.uint(o)) for o, e in c.of(FACE_TEXCOORDS) if e-o >= 4]
    uv = [(o, (e-o-4)//12) for o, e in c.of(TEXCOORDS)]
    first_tie = 0
    for j, ((po, pe), (fo, fe)) in enumerate(zip(points, faces)):
        p = c.floats(po, (pe-po)//12*3).reshape(-1, 3); n = (fe-fo)//24
        f = c.ints(fo, n*6).reshape(-1, 6)[:, :3]
        if len(f) and (f.min() < 0 or f.max() >= len(p)): raise GrannyError(f'{model.path.name}: mesh {j+1} refers to points it does not have.')
        corner = []; wanted = n                                      # texture faces may come in several blocks, by material
        exact = [b for b in face_uv if b[2] == n]
        for b in exact[:1] or list(face_uv):
            if b[2] > wanted: continue
            o, e, count = b; face_uv.remove(b); wanted -= count
            if not count: continue
            width = (e-o-4)//count//4; row = c.ints(o+4, count*width).reshape(count, width)
            corner.append(row[:, [2, 4, 6]] if width >= 7 else row[:, 1:4])
            if not wanted: break
        corner = np.concatenate(corner) if corner else np.zeros((0, 3), int)
        coords = np.zeros((0, 2))
        if len(corner) == n and n:
            fits = [b for b in uv if b[1] > corner.max()]
            if fits:
                best = min(fits, key=lambda b: b[1]); uv.remove(best)
                coords = c.floats(best[0]+4, best[1]*3).reshape(-1, 3)[:, :2]
        if not len(coords): corner = np.zeros((0, 3), int); model.warnings.append(f'mesh {j+1} has no usable texture coordinates')
        owner, bone, weight = [], [], []
        if j < len(skins):
            o, e = skins[j]; count, last = (int(x) for x in c.ints(o, 2)); o += 12
            for v in range(count):
                k = c.uint(o); o += 4
                for _ in range(k):
                    local, w = struct.unpack_from('<if', c.data, o); o += 8
                    owner.append(v); weight.append(w); bone.append(ties[first_tie+local] if 0 <= first_tie+local < len(ties) else local)
            first_tie += last+1 if count else 0
        if bone and (max(bone) >= len(model.bones) or min(bone) < 0): raise GrannyError(f'{model.path.name}: mesh {j+1} is tied to a bone it does not have.')
        if len(p) and n: model.meshes.append(Mesh(p, f, coords, corner, np.array(bone, int), np.array(owner, int), np.array(weight, float)))


def sample(track, time):
    """(position, rotation) at a time in seconds; None where the track has no keys."""
    position = None if not len(track.positions) else np.array([np.interp(time, track.position_times, track.positions[:, i]) for i in range(3)])
    if not len(track.rotations): return position, None
    t = track.rotation_times; k = int(np.clip(np.searchsorted(t, time)-1, 0, max(len(t)-2, 0)))
    a, b = track.rotations[k], track.rotations[min(k+1, len(t)-1)]
    u = 0. if len(t) < 2 or t[k+1] <= t[k] else float(np.clip((time-t[k])/(t[k+1]-t[k]), 0, 1))
    q = a*(1-u) + (b if a @ b >= 0 else -b)*u
    return position, q/max(np.linalg.norm(q), 1e-12)
