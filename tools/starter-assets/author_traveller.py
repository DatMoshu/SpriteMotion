"""Author the original CC0 traveller set: simple equipment modelled directly on the UO rest pose. Runs inside Blender.

    blender -b --factory-startup --python tools/starter-assets/author_traveller.py -- examples/cc0-starter [name ...]

Every piece is built from primitive cross-sections typed in below (metres, Z up, facing -Y). The script never opens the
UO model and copies no body geometry; the numbers are ordinary measurements of the rest pose, like a tailor's. The
outfit mapping marks these parts `space: target`, `bind: canonical` (docs/asset-packs.md). Geometry: CC0-1.0, see
examples/cc0-starter/supplement-license.txt. Updates the files' entries in sources.json.
"""
import hashlib
import json
import math
from pathlib import Path
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

ARGS = sys.argv[sys.argv.index('--') + 1:]
OUT, ONLY = Path(ARGS[0]).resolve(), set(ARGS[1:])
COLORS = {  # sRGB
    'linen': '#c9b88c', 'linen shade': '#8d7a52', 'wool': '#54412f', 'wool dark': '#38291d', 'cloak': '#2f6472',
    'cloak trim': '#c79a45', 'boot': '#7b4a26', 'boot cuff': '#a06a38', 'sole': '#33231a', 'glove': '#6d4524',
    'glove cuff': '#96642f', 'belt': '#4a2c18', 'brass': '#d9a93f', 'hair': '#5e3519', 'hair light': '#7d4c25',
    'cap': '#8c3a2b', 'cap band': '#5a2219', 'feather': '#e6dcc0', 'steel': '#8b98a6', 'steel dark': '#56626f', 'blade': '#dfe6ee', 'blade dark': '#a3afbd',
    'jerkin': '#75502f', 'surcoat': '#7d2f2c', 'surcoat light': '#d8c79a', 'kilt': '#4a6340', 'kilt light': '#86915a', 'robe': '#4b4a86',
    'robe shade': '#2f2e58', 'bone': '#d8ccae', 'wood': '#7d5730', 'wood dark': '#5b3d20'}


def material(name):
    found = bpy.data.materials.get(name)
    if found: return found
    rgb = [int(COLORS[name][i:i+2], 16)/255 for i in (1, 3, 5)]
    rgb = [c/12.92 if c <= .04045 else ((c+.055)/1.055)**2.4 for c in rgb]
    mat = bpy.data.materials.new(name); mat.use_nodes = True
    shader = mat.node_tree.nodes.get('Principled BSDF')
    shader.inputs['Base Color'].default_value = (*rgb, 1); shader.inputs['Roughness'].default_value = .85
    return mat


def new_object(name, verts, faces):
    mesh = bpy.data.meshes.new(name); mesh.from_pydata([tuple(v) for v in verts], [], faces); mesh.update()
    ob = bpy.data.objects.new(name, mesh); bpy.context.scene.collection.objects.link(ob)
    return ob


def loft(rings, segments=28):
    """Closed tube through rings (centre, axis direction, side radius, front radius (-Y), back radius (+Y))."""
    verts, faces = [], []
    for centre, axis, side, front, back in rings:
        axis = Vector(axis).normalized(); depth = Vector((0, 1, 0)); depth = (depth - axis*depth.dot(axis)).normalized()
        across = depth.cross(axis)
        for k in range(segments):
            a = 2*math.pi*k/segments; y = math.sin(a)
            verts.append(Vector(centre) + across*side*math.cos(a) + depth*(back if y > 0 else front)*y)
    n = len(rings)
    for r in range(n-1):
        for k in range(segments):
            j = (k+1) % segments; a, b = r*segments, (r+1)*segments
            faces.append((a+k, a+j, b+j, b+k))
    faces += [tuple(range(segments))[::-1], tuple(range((n-1)*segments, n*segments))]
    return verts, faces


def limb(start, end, profile, y=0.):
    """Tube along a limb; profile rows are (t, outer side, inner side, front, back) with t along start-end."""
    start, end = Vector(start), Vector(end); axis = end-start; unit = axis.normalized(); across = Vector((0, 1, 0)).cross(unit).normalized()
    sign = 1 if across.x*(1 if start.x >= 0 else -1) > 0 else -1
    rings = []
    for t, outer, inner, front, back in profile:
        rings.append((start + axis*t + across*sign*(outer-inner)/2 + Vector((0, y, 0)), axis, (outer+inner)/2, front, back))
    return loft(rings)


def ball(centre, radii, segments=20, rings=12):
    verts, faces = [], []
    for r in range(1, rings):
        p = math.pi*r/rings
        for k in range(segments):
            a = 2*math.pi*k/segments
            verts.append(Vector(centre) + Vector((radii[0]*math.sin(p)*math.cos(a), radii[1]*math.sin(p)*math.sin(a), radii[2]*math.cos(p))))
    for r in range(rings-2):
        for k in range(segments):
            j = (k+1) % segments; a, b = r*segments, (r+1)*segments; faces.append((a+k, b+k, b+j, a+j))
    top, bottom = len(verts), len(verts)+1
    verts += [Vector(centre)+Vector((0, 0, radii[2])), Vector(centre)-Vector((0, 0, radii[2]))]
    for k in range(segments):
        j = (k+1) % segments; last = (rings-2)*segments
        faces += [(top, k, j), (bottom, last+j, last+k)]
    return verts, faces


def modify(ob, kind, **settings):
    mod = ob.modifiers.new(kind, kind)
    for key, value in settings.items(): setattr(mod, key, value)
    bpy.context.view_layer.objects.active = ob; bpy.ops.object.modifier_apply(modifier=mod.name)


def solid(name, pieces, paint, voxel=.012, smooth=4, target=5200, folds=None):
    """Union of closed pieces as one smooth skin. paint(point) names each face's material; folds(point) is a push along the normal."""
    verts, faces = [], []
    for v, f in pieces:
        base = len(verts); verts += v; faces += [tuple(i+base for i in face) for face in f]
    ob = new_object(name, verts, faces)
    bm = bmesh.new(); bm.from_mesh(ob.data); bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(ob.data); bm.free()
    modify(ob, 'REMESH', mode='VOXEL', voxel_size=voxel)
    if smooth: modify(ob, 'SMOOTH', factor=.5, iterations=smooth)
    if folds:
        normals = [v.normal.copy() for v in ob.data.vertices]
        for v, n in zip(ob.data.vertices, normals): v.co += n*folds(v.co)
    if len(ob.data.polygons) > target: modify(ob, 'DECIMATE', ratio=target/len(ob.data.polygons))
    return finish(ob, paint)


def finish(ob, paint):
    slots = {}
    for face in ob.data.polygons:
        name = paint if isinstance(paint, str) else paint(face.center)
        if name not in slots: slots[name] = len(ob.data.materials); ob.data.materials.append(material(name))
        face.material_index = slots[name]; face.use_smooth = True
    return ob


def shell(name, centre, radius, paint, segments=48, rings=32):
    """Closed star-shaped skin around a centre: radius(azimuth 0=front..180=back, elevation, side) in metres."""
    verts, faces = ball((0, 0, 0), (1, 1, 1), segments, rings); out = []
    for v in verts:
        az = math.degrees(math.atan2(abs(v.x), -v.y)); el = math.degrees(math.asin(max(-1, min(1, v.z))))
        out.append(Vector(centre) + v*radius(az, el, v.x))
    ob = new_object(name, out, faces)
    return finish(ob, paint)


def step(value, low, high):
    t = max(0., min(1., (value-low)/(high-low))); return t*t*(3-2*t)


def both(function): return [piece for sign in (1, -1) for piece in function(sign)]


SKULL = Vector((0, -.09, 1.72))
SHOULDER, ELBOW, WRIST = (.215, -.034, 1.45), (.389, -.034, 1.241), (.595, -.034, .996)
HIP, KNEE, ANKLE = (.092, 0, .955), (.143, 0, .519), (.187, 0, .101)


def mirror(p, sign): return (p[0]*sign, p[1], p[2])


def skull(az, el):
    """Average skull radius from SKULL without the face: a rounded box, longer front to back."""
    a, e = math.radians(az), math.radians(el)
    x, y, z = abs(math.sin(a)*math.cos(e)), math.cos(a)*math.cos(e), math.sin(e)
    return 1/math.sqrt((x/.106)**2 + (y/(.137 if y > 0 else .146))**2 + (z/(.137 if z > 0 else .15))**2)


def shirt():
    torso = [((0, -.018, .93), .222, .19, .172), ((0, -.022, 1.02), .212, .178, .16), ((0, -.028, 1.1), .206, .172, .15),
             ((0, -.034, 1.2), .212, .176, .152), ((0, -.036, 1.31), .222, .185, .176), ((0, -.032, 1.4), .222, .178, .176),
             ((0, -.026, 1.47), .206, .15, .155), ((0, -.03, 1.535), .165, .128, .12), ((0, -.04, 1.575), .128, .108, .088)]
    pieces = [loft([(c, (0, 0, 1), s, f, b) for c, s, f, b in torso], 36)]
    pieces += both(lambda s: [limb(mirror(SHOULDER, s), mirror(ELBOW, s), [(-.18, .11, .1, .125, .125), (.1, .128, .115, .138, .142), (.45, .118, .108, .128, .13), (.8, .108, .098, .125, .112), (1.05, .1, .095, .112, .1)]),
                              limb(mirror(ELBOW, s), mirror(WRIST, s), [(-.08, .1, .095, .11, .1), (.25, .1, .092, .1, .098), (.55, .092, .084, .09, .094), (.78, .08, .072, .083, .086), (.88, .07, .062, .076, .076)])])

    def paint(p):
        x = abs(p.x)
        if p.z < .965 and x < .25: return 'linen shade'
        if x > .24 and (Vector((x, p.y, p.z))-Vector(ELBOW)).dot((Vector(WRIST)-Vector(ELBOW)).normalized()) > .243: return 'linen shade'
        if p.z > 1.545 and x < .16: return 'linen shade'
        if p.y < -.12 and x < .022 and p.z > 1.33: return 'linen shade'
        return 'linen'

    def folds(p):
        x = abs(p.x)
        if x > .27:  # a few uneven creases at the elbow, not a ribbed tube
            return .0045*math.sin((x*1.2-p.z)*38+p.y*14)*step(.17-abs(x-.4), 0, .14)
        return .007*math.sin(p.x*62+p.z*5)*step(1.28-p.z, 0, .25) + .004*math.sin((p.z*1.1+x*1.6)*55)*step(p.z, 1.2, 1.35)
    return [solid('Linen shirt', pieces, paint, folds=folds)]


def pants():
    pieces = [loft([((0, -.01, .87), (0, 0, 1), .2, .16, .16), ((0, -.012, .95), (0, 0, 1), .208, .172, .16), ((0, -.02, 1.03), (0, 0, 1), .2, .172, .145), ((0, -.022, 1.09), (0, 0, 1), .197, .17, .142)], 36),
              ball((0, -.012, .885), (.125, .158, .1))]
    pieces += both(lambda s: [limb(mirror(HIP, s), mirror(KNEE, s), [(-.05, .11, .1, .15, .15), (.2, .128, .094, .148, .146), (.45, .124, .1, .148, .13), (.7, .112, .1, .14, .125), (1.0, .102, .096, .118, .125)]),
                              limb(mirror(KNEE, s), mirror(ANKLE, s), [(-.06, .102, .096, .118, .125), (.2, .108, .09, .102, .142), (.45, .108, .088, .095, .138), (.7, .09, .072, .09, .108)])])

    def folds(p): return .005*math.sin(p.z*58+p.x*22) if p.z < .85 else 0
    return [solid('Wool trousers', pieces, lambda p: 'wool dark' if p.z > 1.055 or (abs(abs(p.x)-.235) < .018 and p.z > .5) else 'wool', folds=folds)]


def boots():
    pieces = both(lambda s: [
        limb(mirror(KNEE, s), mirror(ANKLE, s), [(.26, .118, .1, .112, .152), (.36, .118, .1, .112, .152), (.38, .106, .087, .096, .138), (.6, .098, .08, .092, .118), (.85, .08, .068, .096, .096), (1.02, .08, .068, .1, .1)]),
        ball((s*.196, -.02, .068), (.078, .118, .082)), ball((s*.197, -.13, .05), (.085, .128, .062)),
        loft([((s*.196, .08, .012), (0, -1, 0), .058, .028, .028), ((s*.196, -.03, .012), (0, -1, 0), .07, .028, .028), ((s*.198, -.15, .012), (0, -1, 0), .084, .028, .028), ((s*.196, -.245, .014), (0, -1, 0), .058, .026, .026)], 20)])

    def paint(p):
        if p.z < .022: return 'sole'
        t = (KNEE[2]-p.z)/(KNEE[2]-ANKLE[2])
        return 'boot cuff' if t < .375 else 'boot cuff' if abs(t-.86) < .04 else 'boot'
    return [solid('Leather boots', pieces, paint, voxel=.009, smooth=3, target=7000)]


def gloves():
    fingers = [((.621, -.077, .972), (.602, -.123, .921), (.603, -.149, .873)), ((.675, -.087, .936), (.69, -.096, .901), (.694, -.101, .86)),
               ((.684, -.046, .944), (.703, -.039, .9), (.711, -.034, .858)), ((.682, -.014, .949), (.701, .003, .912), (.709, .017, .873)), ((.671, .018, .948), (.681, .034, .922), (.685, .049, .895))]

    def hand(s):
        made = [limb(mirror(ELBOW, s), mirror(WRIST, s), [(.62, .092, .084, .092, .096), (.72, .088, .08, .092, .094), (.76, .074, .066, .078, .08), (1.0, .062, .056, .072, .07)]),
                limb(mirror(WRIST, s), mirror((.711, -.034, .858), s), [(-.12, .058, .052, .07, .066), (.2, .05, .046, .076, .07), (.5, .04, .04, .072, .068), (.62, .03, .03, .06, .058)])]
        for joints in fingers:
            for a, b in zip(joints, joints[1:]): made.append(limb(mirror(a, s), mirror(b, s), [(-.2, .021, .021, .021, .021), (.5, .0215, .0215, .0215, .0215), (1.15, .017, .017, .017, .017)]))
        return made

    def paint(p):
        t = (Vector((abs(p.x), p.y, p.z))-Vector(ELBOW)).dot((Vector(WRIST)-Vector(ELBOW)).normalized())/(Vector(WRIST)-Vector(ELBOW)).length
        return 'glove cuff' if t < .745 else 'glove'
    return [solid('Leather gloves', both(hand), paint, voxel=.007, smooth=2, target=8000)]


def belt():
    def ring(z, grow): return ((0, -.022, z), (0, 0, 1), .211+grow, .18+grow, .16+grow)
    band = solid('Belt', [loft([ring(1.005, 0), ring(1.015, .012), ring(1.065, .012), ring(1.075, 0)], 40)], 'belt', voxel=.009, smooth=1, target=3000)
    buckle = finish(new_object('Buckle', *loft([((0, -.225, 1.0), (0, 0, 1), .036, .018, .02), ((0, -.225, 1.08), (0, 0, 1), .036, .018, .02)], 12)), 'brass')
    pouch = solid('Pouch', [ball((.165, -.14, .985), (.05, .04, .062))], lambda p: 'glove cuff' if p.z > 1.0 else 'glove', voxel=.008, smooth=1, target=900)
    return [band, buckle, pouch]


def cloak():
    """A collar clasped at the neck, then one sheet down the back that widens to the calf. It stays between the arms: a cape
    over the shoulders is cut into loose patches by every arm swing, because the client draws it as one flat layer."""
    rows, cols = 34, 61
    levels = [(0, 1.602, .118, .118, 126), (.07, 1.575, .165, .138, 114), (.15, 1.535, .205, .168, 88), (.24, 1.455, .222, .19, 70), (.4, 1.27, .235, .205, 64),
              (.6, .98, .27, .232, 62), (.8, .67, .32, .268, 62), (1., .36, .375, .312, 62)]
    verts = []
    for r in range(rows):
        t = r/(rows-1); k = next(i for i in range(len(levels)-1) if t <= levels[i+1][0]+1e-9); a, b = levels[k], levels[k+1]
        u = (t-a[0])/(b[0]-a[0]); z, sx, sy, half = (a[i]+(b[i]-a[i])*u for i in range(1, 5))
        for c in range(cols):
            v = 2*c/(cols-1)-1; ang = math.radians(v*half); wave = 1+.085*step(t, .25, .75)*math.cos(v*math.pi*5)
            verts.append(Vector((sx*math.sin(ang)*wave, -.025+sy*math.cos(ang)*wave, z+.012*step(t, .8, 1)*math.cos(v*math.pi*5))))
    faces = [(r*cols+c, r*cols+c+1, (r+1)*cols+c+1, (r+1)*cols+c) for r in range(rows-1) for c in range(cols-1)]
    ob = new_object('Travelling cloak', verts, faces)
    for name in ('cloak', 'cloak trim'): ob.data.materials.append(material(name))
    for i, face in enumerate(ob.data.polygons):
        r, c = divmod(i, cols-1); face.material_index = int(r >= rows-3 or r < 2); face.use_smooth = True
    modify(ob, 'SOLIDIFY', thickness=.012, offset=0)
    clasps = [finish(new_object('Clasp', *ball((s*.128, -.092, 1.578), (.03, .028, .03), 12, 8)), 'brass') for s in (1, -1)]
    return [ob, *clasps]


def hair():
    def radius(az, el, x):
        # Hair line: high over the brow, down in front of the ears, to the nape at the back.
        line = 47 if az < 40 else 47-step(az, 40, 80)*52 if az < 80 else -5-step(az, 80, 114)*43
        side = 1 if x >= 0 else -1
        lock = math.sin(math.radians(az)*8.5+side*.9+math.sin(math.radians(el)*3)*.8)
        on = step(el, line-5+lock*5, line+4+lock*5)
        # Combed from a parting left of the crown: grooves between locks deepen toward the ends, longer at the nape.
        ends = 1-step(el, 5, 70)*.75
        part = .045*math.exp(-((x-.28)/.07)**2)*step(el, 30, 60)*step(120-az, 0, 30)
        return skull(az, el)*(.8+on*(.3+.07*step(az, 30, 90)+.055*lock*ends+.05*step(az, 100, 150)*step(20-el, 0, 40)-part))

    def paint(p):
        d = p-SKULL; az = math.atan2(abs(d.x), -d.y)
        return 'hair light' if math.sin(az*8.5+(1 if d.x >= 0 else -1)*.9+math.sin(math.asin(max(-1, min(1, d.z/d.length)))*3)*.8) > .3 else 'hair'
    return [shell('Hair', SKULL, radius, paint, 72, 44)]


def beard():
    centre = SKULL+Vector((0, -.035, -.08))

    def radius(az, el, x):
        # Full beard from the ears round the jaw; the sheet sinks into the face above the upper lip and behind the ear.
        top = -7-step(az, 0, 24)*3+step(az, 50, 88)*42
        on = step(el, top+7, top-5)*(1-step(az, 84, 100))*step(el, -86, -62)
        a, e = math.radians(az), math.radians(el)
        jaw = 1/math.sqrt((math.sin(a)*math.cos(e)/.1)**2+(math.cos(a)*math.cos(e)/.128)**2+(math.sin(e)/.1)**2)
        return jaw*(.6+on*(.53+.05*math.sin(math.radians(az)*9)*step(-el, 5, 40)))
    return [shell('Beard', centre, radius, lambda p: 'hair light' if math.sin(math.atan2(abs(p.x), -(p.y-centre.y))*9) > .35 else 'hair', 64, 36)]


def cap():
    """The example of a new item: a wool cap with a turned band, a slouched crown and a feather."""
    tilt = Matrix.Translation(SKULL) @ Matrix.Rotation(math.radians(-9), 4, 'X') @ Matrix.Translation(-SKULL)
    crown = solid('Cap crown', [loft([((0, -.095, 1.755), (0, 0, 1), .135, .155, .15), ((0, -.09, 1.8), (0, 0, 1), .152, .168, .172), ((0, -.075, 1.85), (0, 0, 1), .15, .16, .178),
                                      ((.008, -.06, 1.893), (0, 0, 1), .115, .12, .14), ((.012, -.045, 1.912), (0, 0, 1), .05, .055, .06)], 32)], 'cap', voxel=.01, smooth=3, target=2600)
    band = solid('Cap band', [loft([((0, -.095, 1.742), (0, 0, 1), .138, .16, .155), ((0, -.095, 1.752), (0, 0, 1), .15, .172, .167), ((0, -.095, 1.79), (0, 0, 1), .152, .174, .169), ((0, -.095, 1.8), (0, 0, 1), .138, .16, .155)], 32)], 'cap band', voxel=.008, smooth=1, target=2400)
    blade = []
    for t in range(9):
        u = t/8; blade.append(((.15+.014*u, -.13+.24*u, 1.775+.15*math.sin(u*2.0)), .009+.02*math.sin(math.pi*min(1, u*.93+.05))))
    plume = finish(new_object('Feather', *loft([(c, (.12, 1, 1.1-1.6*i/8), w*.6, w*1.5, w*1.5) for i, (c, w) in enumerate(blade)], 10)), 'feather')
    for ob in (crown, band, plume): ob.data.transform(tilt)
    return [crown, band, plume]


def sword():
    """Upright: grip at the bottom, blade along +Z, edges along X. One sprite pixel is 28 mm: thinner than that, the blade
    breaks into dots when it is seen edge-on. Like the originals it is broader and brighter than a real one, or it is lost."""
    def plate(half_x, half_y, z0, z1, tip=0.):
        ring = [(-1, 0), (-.5, -1), (.5, -1), (1, 0), (.5, 1), (-.5, 1)]          # flat faces, bevelled edges
        v = [(x*half_x*k, y*half_y, z) for z, k in ((z0, 1), (z1, .8)) for x, y in ring]
        f = [(i, (i+1) % 6, 6+(i+1) % 6, 6+i) for i in range(6)] + [(5, 4, 3, 2, 1, 0)]
        if tip: v.append((0, 0, z1+tip)); f += [(6+i, 6+(i+1) % 6, 12) for i in range(6)]
        else: f.append((6, 7, 8, 9, 10, 11))
        return [Vector(p) for p in v], f
    blade = finish(new_object('Blade', *plate(.047, .025, .2, .86, .1)), lambda p: 'blade' if p.x < 0 else 'blade dark')
    for face in blade.data.polygons: face.use_smooth = False
    guard = finish(new_object('Guard', *loft([((-.115, 0, .19), (1, 0, 0), .018, .02, .02), ((0, 0, .185), (1, 0, 0), .022, .024, .024), ((.115, 0, .19), (1, 0, 0), .018, .02, .02)], 10)), 'brass')
    grip = finish(new_object('Grip', *loft([((0, 0, .04), (0, 0, 1), .018, .018, .018), ((0, 0, .18), (0, 0, 1), .02, .018, .018)], 10)), 'belt')
    pommel = finish(new_object('Pommel', *ball((0, 0, .03), (.03, .026, .03), 10, 8)), 'brass')
    return [blade, guard, grip, pommel]


def shield():
    """Upright round shield, face toward -Y, slightly domed."""
    def disc(r0, r1, y0, y1, bulge=0.):
        verts, faces, n, m = [], [], 40, 7
        for back in (0, 1):
            for i in range(m+1):
                r = r0+(r1-r0)*i/m
                for k in range(n):
                    a = 2*math.pi*k/n; dome = bulge*(1-(r/.27)**2); verts.append(Vector((r*math.cos(a), (y1 if back else y0)-dome, r*math.sin(a))))
        size = (m+1)*n
        for back in (0, 1):
            for i in range(m):
                for k in range(n):
                    j = (k+1) % n; a, b = back*size+i*n, back*size+(i+1)*n; q = (a+k, b+k, b+j, a+j); faces.append(q[::-1] if back else q)
        for ring in (0, m):
            for k in range(n):
                j = (k+1) % n; a = ring*n; q = (a+k, a+j, size+a+j, size+a+k); faces.append(q if ring else q[::-1])
        return verts, faces
    planks = finish(new_object('Planks', *disc(.02, .25, 0, .02, .045)), lambda p: 'wood dark' if int((p.x+.3)/.062) % 2 else 'wood')
    rim = finish(new_object('Rim', *disc(.238, .275, -.012, .028, .045)), 'steel dark')
    boss = finish(new_object('Boss', *ball((0, -.045, 0), (.07, .045, .07), 20, 12)), 'steel')
    return [planks, rim, boss]


def torso(grow=0., hem=.93, neck=1.575):
    """The shirt's trunk, let out by `grow`, cut at hem and neck."""
    rows = [(.8, -.012, .222, .196, .182), (.93, -.018, .222, .19, .172), (1.02, -.022, .212, .178, .16), (1.1, -.028, .206, .172, .15), (1.2, -.034, .212, .176, .152),
            (1.31, -.036, .222, .185, .176), (1.4, -.032, .222, .178, .176), (1.47, -.026, .206, .15, .155), (1.535, -.03, .165, .128, .12), (1.575, -.04, .128, .108, .088)]

    def at(z):
        k = next((i for i in range(len(rows)-1) if z <= rows[i+1][0]), len(rows)-2); a, b = rows[k], rows[k+1]; u = (z-a[0])/(b[0]-a[0])
        return [a[i]+(b[i]-a[i])*u for i in range(5)]
    levels = [hem] + [r[0] for r in rows if hem+.02 < r[0] < neck-.02] + [neck]
    return loft([((0, y, z), (0, 0, 1), s+grow, f+grow, b+grow) for z, y, s, f, b in map(at, levels)], 40)


def skirt_loft(top, hem, flare):
    """Hanging cloth from the waist: wide enough at the hem for a stride."""
    steps = 9; rings = []
    for i in range(steps):
        u = i/(steps-1); z = top+(hem-top)*u
        rings.append(((0, -.02+.01*u, z), (0, 0, 1), .222+flare*u, .19+flare*1.1*u, .172+flare*1.05*u))
    return loft(rings, 48)


def pleats(count, depth, top, hem):
    def push(p):
        a = math.atan2(p.x, -p.y); return depth*math.sin(a*count)*step(top-p.z, 0, (top-hem)*.6) if p.z < top else 0
    return push


def chest():
    """Studded leather cuirass with shoulder caps."""
    caps = both(lambda s: [ball((s*.225, -.03, 1.462), (.115, .145, .085))])

    def paint(p):
        if p.z < .955 or p.z > 1.535 or (abs(p.x) > .3): return 'belt'
        if p.y < -.1 and abs(p.x) < .02: return 'belt'
        row = math.sin((p.z-.98)*2*math.pi/.115); col = math.sin(math.atan2(p.x, -p.y)*12)
        return 'brass' if row > .55 and col > .5 else 'jerkin'
    return [solid('Leather cuirass', [torso(.024, .92, 1.55)]+caps, paint, voxel=.011, target=7000)]


def tunic():
    """Knee-length surcoat with a contrasting front panel."""
    pieces = [torso(.02, .93, 1.565), skirt_loft(1.0, .6, .075)] + both(lambda s: [ball((s*.215, -.03, 1.455), (.1, .14, .085))])

    def paint(p):
        if p.z < .632 or p.z > 1.535: return 'cloak trim'
        a = abs(math.atan2(p.x, -p.y)); return 'surcoat light' if a < .42 or a > math.pi-.42 else 'surcoat'
    return [solid('Surcoat', pieces, paint, folds=pleats(9, .01, .98, .6), target=7000)]


def arms():
    """Steel pauldrons and vambraces."""
    pieces = both(lambda s: [ball((s*.26, -.034, 1.425), (.15, .162, .125)),
        limb(mirror(SHOULDER, s), mirror(ELBOW, s), [(.35, .142, .13, .148, .15), (.55, .135, .125, .146, .146), (.62, .122, .112, .135, .135), (1.0, .11, .106, .124, .116)]),
        ball((s*.39, -.034, 1.238), (.118, .13, .118)),
        limb(mirror(ELBOW, s), mirror(WRIST, s), [(.05, .11, .1, .112, .11), (.3, .106, .098, .106, .104), (.75, .086, .078, .088, .092), (.92, .082, .074, .086, .09)])])

    def paint(p):
        q = Vector((abs(p.x), p.y, p.z)); t = (q-Vector(ELBOW)).dot((Vector(WRIST)-Vector(ELBOW)).normalized())
        if .05 < t < .075 or .25 < t: return 'brass'
        u = (q-Vector(SHOULDER)).dot((Vector(ELBOW)-Vector(SHOULDER)).normalized())
        return 'steel dark' if .135 < u < .16 or .185 < u < .2 else 'steel'
    return [solid('Steel arms', pieces, paint, voxel=.011, smooth=3, target=7500)]


def leg_armor():
    """Steel cuisses, knee cops and greaves over dark hose."""
    pieces = [loft([((0, -.01, .87), (0, 0, 1), .206, .166, .166), ((0, -.02, 1.03), (0, 0, 1), .206, .178, .152), ((0, -.022, 1.085), (0, 0, 1), .203, .176, .148)], 36), ball((0, -.012, .885), (.13, .164, .106))]
    pieces += both(lambda s: [limb(mirror(HIP, s), mirror(KNEE, s), [(-.05, .116, .104, .155, .155), (.2, .136, .1, .158, .152), (.5, .13, .106, .156, .136), (.85, .112, .102, .134, .13), (1.0, .11, .1, .128, .13)]),
        ball((s*.145, -.025, .52), (.12, .13, .078)), limb(mirror(KNEE, s), mirror(ANKLE, s), [(-.05, .108, .1, .122, .13), (.2, .116, .098, .112, .148), (.5, .114, .092, .102, .142), (.8, .092, .076, .1, .108), (.93, .088, .074, .104, .1)])])

    def paint(p):
        if p.z > .83 or (p.y > .075 and p.z > .3 and p.z < .8): return 'wool dark'
        if .455 < p.z < .475 or .57 < p.z < .59 or p.z < .16: return 'brass'
        return 'steel dark' if .68 < p.z < .695 else 'steel'
    return [solid('Steel legs', pieces, paint, voxel=.011, smooth=3, target=7500)]


def skirt():
    return [solid('Pleated kilt', [skirt_loft(1.085, .5, .115)], lambda p: 'belt' if p.z > 1.045 else 'kilt light' if p.z < .53 or math.sin(math.atan2(p.x, -p.y)*13) > .72 else 'kilt',
                  folds=pleats(13, .011, 1.04, .5), voxel=.013, target=7000)]


def robe():
    pieces = [torso(.018, .93, 1.57), skirt_loft(1.02, .1, .155)]
    pieces += both(lambda s: [limb(mirror(SHOULDER, s), mirror(ELBOW, s), [(-.18, .12, .11, .135, .135), (.1, .138, .125, .148, .152), (.5, .13, .122, .14, .142), (1.05, .122, .118, .132, .126)]),
                              limb(mirror(ELBOW, s), mirror(WRIST, s), [(-.08, .122, .118, .132, .124), (.4, .118, .118, .128, .128), (.86, .118, .13, .134, .134)])])

    def paint(p):
        x = abs(p.x); q = Vector((x, p.y, p.z)); t = (q-Vector(ELBOW)).dot((Vector(WRIST)-Vector(ELBOW)).normalized())
        if p.z < .15 or (x > .3 and t > .235 and p.z > .8) or (p.z > 1.54 and x < .2): return 'cloak trim'
        if p.y < -.1 and x < .024: return 'cloak trim'
        return 'robe shade' if 1.0 < p.z < 1.055 and x < .27 else 'robe'
    return [solid('Long robe', pieces, paint, folds=pleats(11, .014, .98, .1), voxel=.014, target=8500)]


def gorget():
    ring = lambda z, y, s, f, b: ((0, y, z), (0, 0, 1), s, f, b)
    return [solid('Gorget', [loft([ring(1.455, -.03, .19, .165, .15), ring(1.49, -.035, .186, .162, .142), ring(1.53, -.045, .15, .135, .115), ring(1.555, -.052, .134, .118, .106), ring(1.605, -.055, .132, .112, .11)], 36)],
                  lambda p: 'brass' if p.z > 1.59 or p.z < 1.468 else 'steel dark' if 1.535 < p.z < 1.548 else 'steel', voxel=.009, smooth=2, target=3200)]


def mask():
    centre = SKULL+Vector((0, -.02, -.02))

    def radius(az, el, x):
        on = (1-step(az, 62, 76))*step(el, -52, -40)*(1-step(el, 34, 46)); a, e = math.radians(az), math.radians(el)
        face = 1/math.sqrt((math.sin(a)*math.cos(e)/.112)**2+(math.cos(a)*math.cos(e)/.15)**2+(math.sin(e)/.16)**2)
        return face*(.62+on*.53+on*.07*math.exp(-(az/14)**2)*step(-el, -6, 18))

    def paint(p):
        d = p-centre; el = math.degrees(math.asin(max(-1, min(1, d.z/d.length)))); az = math.degrees(math.atan2(abs(d.x), -d.y))
        if 12 < az < 36 and 4 < el < 17: return 'sole'
        return 'brass' if el > 28 or az > 56 else 'bone'
    return [shell('Carved mask', centre, radius, paint, 72, 48)]


def backpack():
    """Leather pack with a flap, a bedroll and shoulder straps."""
    bag = solid('Pack', [loft([((0, .235, 1.03), (0, 0, 1), .125, .085, .085), ((0, .24, 1.08), (0, 0, 1), .15, .1, .1), ((0, .235, 1.28), (0, 0, 1), .145, .095, .092), ((0, .225, 1.345), (0, 0, 1), .11, .07, .07)], 28), ball((0, .33, 1.13), (.09, .045, .065))],
                lambda p: 'glove cuff' if p.z > 1.235 else 'brass' if abs(p.x) < .02 and p.z > 1.2 else 'glove', voxel=.011, smooth=3, target=3600)
    roll = finish(new_object('Bedroll', *loft([((-.19, .22, 1.385), (1, 0, 0), .05, .05, .05), ((-.185, .22, 1.385), (1, 0, 0), .058, .058, .058), ((.185, .22, 1.385), (1, 0, 0), .058, .058, .058), ((.19, .22, 1.385), (1, 0, 0), .05, .05, .05)], 18)),
                  lambda p: 'belt' if .1 < abs(p.x) < .13 else 'linen')
    straps = []
    for s in (1, -1):
        path = [(.125, .16, 1.36), (.135, .1, 1.5), (.14, .0, 1.565), (.14, -.12, 1.52), (.145, -.205, 1.4), (.155, -.21, 1.28), (.18, -.15, 1.16), (.215, -.02, 1.09), (.17, .15, 1.08)]
        points = [Vector(mirror(c, s)) for c in path]
        straps.append(finish(new_object('Strap', *loft([(c, points[min(i+1, len(points)-1)]-points[max(i-1, 0)], .026, .012, .012) for i, c in enumerate(points)], 10)), 'belt'))
    return [bag, roll, *straps]


PIECES = {'shirt': shirt, 'pants': pants, 'boots': boots, 'gloves': gloves, 'belt': belt, 'cloak': cloak, 'hair': hair,
          'beard': beard, 'cap': cap, 'chest': chest, 'tunic': tunic, 'arms': arms, 'leg-armor': leg_armor, 'skirt': skirt, 'robe': robe, 'gorget': gorget,
          'mask': mask, 'backpack': backpack, 'traveller-sword': sword, 'traveller-shield': shield}


def main():
    sources = OUT/'sources.json'; record = json.loads(sources.read_text(encoding='utf-8'))
    for name, build in PIECES.items():
        if ONLY and name not in ONLY: continue
        bpy.ops.wm.read_factory_settings(use_empty=True)
        objects = build(); target = OUT/f'{name}.glb'
        bpy.ops.object.select_all(action='SELECT')
        bpy.ops.export_scene.gltf(filepath=str(target), export_format='GLB', export_animations=False, export_yup=True)
        record[target.name] = {'sha256': hashlib.sha256(target.read_bytes()).hexdigest(),
                               'source': 'Original parametric geometry; tools/starter-assets/author_traveller.py; CC0-1.0'}
        print('AUTHORED', name, sum(len(o.data.vertices) for o in objects), 'vertices', target.stat().st_size, 'bytes', flush=True)
    sources.write_text(json.dumps(record, indent=2)+'\n', encoding='utf-8', newline='\n')


main()
