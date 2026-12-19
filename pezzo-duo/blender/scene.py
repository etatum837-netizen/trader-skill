"""Pezzo + Carlton, episode test: a night medieval town in Blender (Cycles).

python scene.py -- <faces_dir> <out_dir> [--stills f1,f2,...] [--res 540] [--samples 24] [--frames a-b]
Blender is Z-up. The street runs along Y; the camera sits at -Y looking +Y; people face -Y.
"""
import bpy, math, sys, random
from mathutils import Vector

argv = sys.argv[sys.argv.index('--') + 1:]
FACES, OUT = argv[0], argv[1]
opt = {argv[i][2:]: argv[i + 1] for i in range(2, len(argv) - 1, 2)}
FPS, DUR = 24, 14.0
NF = int(FPS * DUR)
D = math.pi / 180

bpy.ops.wm.read_factory_settings(use_empty=True)
S = bpy.context.scene
S.render.fps = FPS; S.frame_start = 1; S.frame_end = NF

# ------------------------------------------------------------------ materials
def mat(name, color, rough=.6, knit=0.0, sheen=0.0, metal=0.0, emit=None, emit_k=0.0, voronoi=None):
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree; b = nt.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (*color, 1)
    b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal
    if sheen: b.inputs['Sheen Weight'].default_value = sheen
    if emit:
        b.inputs['Emission Color'].default_value = (*emit, 1); b.inputs['Emission Strength'].default_value = emit_k
    if knit:  # yarn: vertical wave ribs + fine noise, as bump and colour variation
        tc = nt.nodes.new('ShaderNodeTexCoord'); mp = nt.nodes.new('ShaderNodeMapping')
        mp.inputs['Scale'].default_value = (14, 14, 6)
        wv = nt.nodes.new('ShaderNodeTexWave'); wv.wave_type = 'BANDS'; wv.bands_direction = 'X'
        wv.inputs['Scale'].default_value = 3.0; wv.inputs['Distortion'].default_value = 4.0; wv.inputs['Detail'].default_value = 3
        nz = nt.nodes.new('ShaderNodeTexNoise'); nz.inputs['Scale'].default_value = 80
        mx = nt.nodes.new('ShaderNodeMath'); mx.operation = 'MULTIPLY_ADD'; mx.inputs[1].default_value = .35
        bump = nt.nodes.new('ShaderNodeBump'); bump.inputs['Strength'].default_value = knit
        cm = nt.nodes.new('ShaderNodeMixRGB'); cm.blend_type = 'MULTIPLY'; cm.inputs[0].default_value = .35
        cm.inputs[1].default_value = (*color, 1)
        nt.links.new(tc.outputs['Object'], mp.inputs['Vector']); nt.links.new(mp.outputs['Vector'], wv.inputs['Vector'])
        nt.links.new(wv.outputs['Fac'], mx.inputs[0]); nt.links.new(nz.outputs['Fac'], mx.inputs[2])
        nt.links.new(mx.outputs[0], bump.inputs['Height']); nt.links.new(bump.outputs['Normal'], b.inputs['Normal'])
        nt.links.new(wv.outputs['Color'], cm.inputs[2]); nt.links.new(cm.outputs['Color'], b.inputs['Base Color'])
    if voronoi:  # cobblestones
        tc = nt.nodes.new('ShaderNodeTexCoord'); mp = nt.nodes.new('ShaderNodeMapping'); mp.inputs['Scale'].default_value = (voronoi, voronoi, voronoi)
        vo = nt.nodes.new('ShaderNodeTexVoronoi'); vo.feature = 'DISTANCE_TO_EDGE'
        vc = nt.nodes.new('ShaderNodeTexVoronoi')
        ramp = nt.nodes.new('ShaderNodeValToRGB'); ramp.color_ramp.elements[0].position = .03; ramp.color_ramp.elements[1].position = .13
        ramp.color_ramp.elements[0].color = (.04, .04, .05, 1); ramp.color_ramp.elements[1].color = (*color, 1)
        cv = nt.nodes.new('ShaderNodeValToRGB'); cv.color_ramp.elements[0].color = (.75, .75, .8, 1); cv.color_ramp.elements[1].color = (1.15, 1.1, 1.05, 1)
        mixc = nt.nodes.new('ShaderNodeMixRGB'); mixc.blend_type = 'MULTIPLY'; mixc.inputs[0].default_value = 1
        bump = nt.nodes.new('ShaderNodeBump'); bump.inputs['Strength'].default_value = 1.0
        nt.links.new(tc.outputs['Object'], mp.inputs['Vector']); nt.links.new(mp.outputs['Vector'], vo.inputs['Vector']); nt.links.new(mp.outputs['Vector'], vc.inputs['Vector'])
        nt.links.new(vo.outputs['Distance'], ramp.inputs['Fac']); nt.links.new(vc.outputs['Color'], cv.inputs['Fac'])
        nt.links.new(ramp.outputs['Color'], mixc.inputs[1]); nt.links.new(cv.outputs['Color'], mixc.inputs[2])
        nt.links.new(mixc.outputs['Color'], b.inputs['Base Color'])
        nt.links.new(vo.outputs['Distance'], bump.inputs['Height']); nt.links.new(bump.outputs['Normal'], b.inputs['Normal'])
    return m


def emissive(name, color, k):
    m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree
    nt.nodes.remove(nt.nodes['Principled BSDF']); e = nt.nodes.new('ShaderNodeEmission')
    e.inputs['Color'].default_value = (*color, 1); e.inputs['Strength'].default_value = k
    nt.links.new(e.outputs[0], nt.nodes['Material Output'].inputs['Surface']); return m


def face_mat(png):
    m = bpy.data.materials.new('face_' + png); m.use_nodes = True; nt = m.node_tree
    b = nt.nodes['Principled BSDF']; b.inputs['Roughness'].default_value = .5
    tx = nt.nodes.new('ShaderNodeTexImage'); tx.image = bpy.data.images.load(f'{FACES}/{png}.png')
    nt.links.new(tx.outputs['Color'], b.inputs['Base Color']); nt.links.new(tx.outputs['Alpha'], b.inputs['Alpha'])
    m.blend_method = 'BLEND' if hasattr(m, 'blend_method') else None
    return m


def lin(h):  # hex -> linear rgb
    h = h.lstrip('#'); c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in c)


# ------------------------------------------------------------------ geometry helpers
def box(name, size, loc, m, parent=None, bevel=.12, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc, rotation=rot)
    o = bpy.context.object; o.name = name; o.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel:
        bv = o.modifiers.new('bv', 'BEVEL'); bv.width = bevel; bv.segments = 3; bv.limit_method = 'NONE'
    o.data.materials.append(m)
    for p in o.data.polygons: p.use_smooth = True
    if parent: o.parent = parent; o.matrix_parent_inverse = parent.matrix_world.inverted()
    return o


def cyl(name, r, h, loc, m, parent=None, verts=32, rot=(0, 0, 0), bevel=.05):
    bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=h, location=loc, vertices=verts, rotation=rot)
    o = bpy.context.object; o.name = name; o.data.materials.append(m)
    if bevel: bv = o.modifiers.new('bv', 'BEVEL'); bv.width = bevel; bv.segments = 2; bv.limit_method = 'ANGLE'
    for p in o.data.polygons: p.use_smooth = True
    if parent: o.parent = parent; o.matrix_parent_inverse = parent.matrix_world.inverted()
    return o


def empty(name, loc, parent=None):
    o = bpy.data.objects.new(name, None); S.collection.objects.link(o); o.location = loc
    if parent: o.parent = parent
    return o


def plane(name, w, h, loc, m, parent=None, rot=(90 * D, 0, 0)):
    bpy.ops.mesh.primitive_plane_add(size=1, location=loc, rotation=rot)
    o = bpy.context.object; o.name = name; o.scale = (w, h, 1)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    o.data.materials.append(m)
    if parent: o.parent = parent; o.matrix_parent_inverse = parent.matrix_world.inverted()
    return o


def keep(o, p):  # parent without moving: o stays where it was placed
    bpy.context.view_layer.update(); o.parent = p; o.matrix_parent_inverse = p.matrix_world.inverted()


# ------------------------------------------------------------------ characters (blocky avatars, 5.2 tall)
class Char:
    def __init__(self, name, skin, shirt, sleeve, pants, shoes, faces, knit=.5):
        self.name = name
        self.root = empty(name, (0, 0, 0))
        self.body = empty(name + '_body', (0, 0, 0), self.root)
        ms, msh, msl, mp, mso = mat(name + 'skin', skin, .45), mat(name + 'shirt', shirt, .85, knit=knit, sheen=.4), mat(name + 'sleeve', sleeve, .85, knit=knit, sheen=.4), mat(name + 'pants', pants, .8, knit=knit * .6), mat(name + 'shoe', shoes, .5)
        self.mats = dict(skin=ms, shirt=msh, sleeve=msl, pants=mp)
        box(name + '_torso', (2, 1, 2), (0, 0, 3), msh, self.body)
        self.hipL, self.hipR = empty(name + '_hipL', (-.5, 0, 2), self.body), empty(name + '_hipR', (.5, 0, 2), self.body)
        for hp, x in ((self.hipL, -.5), (self.hipR, .5)):
            box(name + '_leg', (.98, .98, 1.75), (x, 0, 1.12), mp, hp); box(name + '_shoe', (1.02, 1.15, .38), (x, -.06, .19), mso, hp)
        self.shL, self.shR = empty(name + '_shL', (-1.5, 0, 3.8), self.body), empty(name + '_shR', (1.5, 0, 3.8), self.body)
        for sh, x in ((self.shL, -1.5), (self.shR, 1.5)):
            box(name + '_arm', (.96, .96, 1.35), (x, 0, 3.38), msl, sh); box(name + '_hand', (.86, .86, .62), (x, 0, 2.36), ms, sh)
        self.neck = empty(name + '_neck', (0, 0, 4.0), self.body)
        self.head = box(name + '_head', (1.25, 1.2, 1.2), (0, 0, 4.62), ms, self.neck, bevel=.32)
        self.faces = {}
        for f in faces:
            p = plane(f'{name}_f_{f}', 1.08, 1.08, (0, -.615, 4.58), face_mat(f'{name}_{f}'), self.neck)
            self.faces[f] = p

    def set_face(self, frame, which):
        for k, p in self.faces.items():
            p.hide_render = k != which; p.keyframe_insert('hide_render', frame=frame)


def walk_keys(c, f0, f1, x, y0, y1, calm=True, phase=0.0, yaw_fn=None, head_fn=None):
    for f in range(f0, f1 + 1):
        t = (f - 1) / FPS; ph = t * 5.2 + phase; s = math.sin(ph)
        c.root.location = (x, y0 + (y1 - y0) * (f - f0) / max(1, f1 - f0), 0); c.root.keyframe_insert('location', frame=f)
        c.hipL.rotation_euler = (-22 * s * D, 0, 0); c.hipR.rotation_euler = (22 * s * D, 0, 0)
        arm = (12 * D, 0, 0) if calm else (20 * s * D, 0, 0)
        c.shL.rotation_euler = arm if calm else (arm[0], 0, -6 * D); c.shR.rotation_euler = arm if calm else (-arm[0], 0, 6 * D)
        c.body.location = (0, 0, .06 * abs(math.cos(ph))); c.body.rotation_euler = (0, 0, 3 * s * D)
        c.neck.rotation_euler = head_fn(t) if head_fn else (0, 0, 0)
        for o in (c.hipL, c.hipR, c.shL, c.shR, c.body, c.neck): o.keyframe_insert('rotation_euler', frame=f)
        c.body.keyframe_insert('location', frame=f)


# ------------------------------------------------------------------ world, town
W = bpy.data.worlds.new('night'); S.world = W; W.use_nodes = True
wn = W.node_tree; bg = wn.nodes['Background']
grad = wn.nodes.new('ShaderNodeTexGradient'); tc = wn.nodes.new('ShaderNodeTexCoord'); mp = wn.nodes.new('ShaderNodeMapping'); mp.inputs['Rotation'].default_value = (0, -90 * D, 0)
ramp = wn.nodes.new('ShaderNodeValToRGB'); ramp.color_ramp.elements[0].color = (*lin('#2a3d7a'), 1); ramp.color_ramp.elements[1].color = (*lin('#070b1e'), 1)
wn.links.new(tc.outputs['Generated'], mp.inputs['Vector']); wn.links.new(mp.outputs['Vector'], grad.inputs['Vector'])
wn.links.new(grad.outputs['Fac'], ramp.inputs['Fac']); wn.links.new(ramp.outputs['Color'], bg.inputs['Color']); bg.inputs['Strength'].default_value = .9

cobble = mat('cobble', lin('#666a84'), .5, voronoi=.9)
bpy.ops.mesh.primitive_plane_add(size=1, location=(0, 20, 0)); g = bpy.context.object; g.scale = (60, 140, 1); bpy.ops.object.transform_apply(scale=True); g.data.materials.append(cobble)

plaster = [mat('pl%d' % i, lin(c), .85) for i, c in enumerate(['#e8dcc0', '#d9c7a6', '#c9b8a0', '#e2cfae'])]
wood, roofm = mat('wood', lin('#3b2416'), .8), [mat('roof%d' % i, lin(c), .7) for i, c in enumerate(['#7a2f2a', '#3d3550', '#5a2f3a'])]
winm = emissive('win', lin('#ffb85a'), 7.0)
for i in range(8):
    for s in (-1, 1):
        y = -8 + i * 9.2; h = 8 + (i * 7 + (s > 0) * 3) % 4; x = s * 10.5; fx = x - s * 3.5
        box('house', (7, 9, h), (x, y, h / 2), plaster[(i + (s > 0)) % 4], bevel=.05)
        for zz in (0, h * .5, h - .3): box('beam', (.3, 9.1, .35), (fx - s * .05, y, zz + .2), wood, bevel=.03)
        for yy in (-4.3, -1.5, 1.5, 4.3): box('beam', (.3, .35, h), (fx - s * .05, y + yy, h / 2), wood, bevel=.03)
        bpy.ops.mesh.primitive_cone_add(vertices=4, radius1=6.6, depth=4.5, location=(x, y, h + 2.2), rotation=(0, 0, 45 * D))
        rf = bpy.context.object; rf.scale = (1.0, 1.0, 1.0); rf.data.materials.append(roofm[(i + (s < 0)) % 3])
        for yy in (-3, 3):
            for zz in (h * .3, h * .75):
                plane('win', 1.6, 2.0, (fx - s * .22, y + yy, zz), winm, rot=(90 * D, 0, 90 * D))
                box('frame', (.2, 1.9, .2), (fx - s * .3, y + yy, zz - 1.05), wood, bevel=.02)
        if i % 2 == 0:
            L = bpy.data.lights.new('wl', 'POINT'); L.energy = 900; L.color = lin('#ffae55'); L.shadow_soft_size = 1.2
            lo = bpy.data.objects.new('wl', L); S.collection.objects.link(lo); lo.location = (fx - s * 2.5, y, h * .55)

flagm = [mat('flag%d' % i, lin(c), .7) for i, c in enumerate(['#d8343a', '#f2c230', '#2f8f5a', '#2f5fd0', '#e86aa0'])]
for by in (-2, 10, 21):
    for k in range(15):
        t = (k + .5) / 15; x = -7 + 14 * t; z = 12.5 - 1.2 * (1 - (2 * t - 1) ** 2)
        bpy.ops.mesh.primitive_cone_add(vertices=3, radius1=.55, depth=.05, location=(x, by, z - .4), rotation=(90 * D, 0, 0))
        fl = bpy.context.object; fl.scale = (1, 1.6, 1); fl.rotation_euler = (90 * D, 0, 180 * D); fl.data.materials.append(flagm[k % 5])

starm = emissive('star', (1, 1, 1), 18); rnd = random.Random(4)
for k in range(140):
    bpy.ops.mesh.primitive_ico_sphere_add(radius=.18 + rnd.random() * .2, subdivisions=1, location=((rnd.random() - .5) * 160, 120 + rnd.random() * 30, 25 + rnd.random() * 60))
    bpy.context.object.data.materials.append(starm)
bpy.ops.mesh.primitive_uv_sphere_add(radius=6, location=(-30, 130, 62)); bpy.context.object.data.materials.append(emissive('moon', lin('#fff1d0'), 6))

moon = bpy.data.lights.new('moon', 'SUN'); moon.energy = 1.4; moon.color = lin('#a9c2ff'); moon.angle = 3 * D
mo = bpy.data.objects.new('moon', moon); S.collection.objects.link(mo); mo.rotation_euler = (55 * D, 0, 200 * D)
rim = bpy.data.lights.new('rim', 'AREA'); rim.energy = 900; rim.size = 8; rim.color = lin('#ffb066')
ro = bpy.data.objects.new('rim', rim); S.collection.objects.link(ro); ro.location = (0, 12, 7); ro.rotation_euler = (-115 * D, 0, 0)

# ------------------------------------------------------------------ the cast
pez = Char('pezzo', lin('#dcae84'), lin('#16161c'), lin('#efe2c2'), lin('#24252e'), lin('#f0f0f0'), ['flat', 'smirk', 'talk', 'talk2'])
blk, cream = mat('beanie', lin('#141418'), .9, knit=.9, sheen=.5), mat('cream', lin('#efe2c2'), .8, knit=.6)
bpy.ops.mesh.primitive_uv_sphere_add(radius=.76, location=(0, .03, 5.0)); bn = bpy.context.object; bn.scale = (1, 1, .78); bn.data.materials.append(blk); keep(bn, pez.neck)
[setattr(pp, 'use_smooth', True) for pp in bn.data.polygons]
cyl('cuff', .8, .3, (0, .02, 4.98), blk, pez.neck, bevel=.1)
hair = mat('twists', lin('#2a1a12'), .7, knit=1.2)
for k in range(9):
    a = (-140 + k * 35) * D
    if abs(a) < 60 * D: continue
    box('twist', (.17, .17, .75), (math.sin(a) * .7, math.cos(a) * .65, 4.45), hair, pez.neck, bevel=.07)
gold = mat('gold', lin('#ffb000'), .28, metal=.8, emit=lin('#ff9000'), emit_k=.45)
bpy.ops.mesh.primitive_torus_add(major_radius=.55, minor_radius=.045, location=(0, -.42, 3.6), rotation=(70 * D, 0, 0)); ch = bpy.context.object; ch.data.materials.append(gold); keep(ch, pez.body)
cyl('pendant', .26, .08, (0, -.53, 3.05), gold, pez.body, rot=(90 * D, 0, 0))
for x in (-.14, 0, .14): bpy.ops.mesh.primitive_cone_add(vertices=4, radius1=.07, depth=.2, location=(x, -.53, 3.38)); c_ = bpy.context.object; c_.data.materials.append(gold); keep(c_, pez.body)
for k in range(4): bpy.ops.mesh.primitive_uv_sphere_add(radius=.06, location=(0, -.52, 3.75 - k * .42)); s_ = bpy.context.object; s_.data.materials.append(cream); keep(s_, pez.body)

car = Char('carlton', lin('#8a5a3c'), lin('#d23238'), lin('#d23238'), lin('#3a5795'), lin('#d23238'), ['grin', 'smirk', 'talk', 'talk2', 'smile'], knit=.7)
box('hair', (1.3, 1.25, .35), (0, .02, 5.25), mat('chair', lin('#140f0c'), .8, knit=.8), car.neck, bevel=.15)
cyl('band', .7, .22, (0, 0, 5.02), mat('band', lin('#f4f4f4'), .8, knit=.8), car.neck, rot=(0, 0, 0))
car.neck.children  # noqa
bpy.ops.mesh.primitive_uv_sphere_add(radius=.07, location=(.66, 0, 4.5)); e_ = bpy.context.object; e_.data.materials.append(gold); keep(e_, car.neck)
cyl('hood', .7, .35, (0, .15, 4.05), car.mats['shirt'], car.body, rot=(80 * D, 0, 0))
for x in (-.3, .3): cyl('string', .04, .7, (x, -.53, 3.55), mat('wstr', (.9, .9, .9), .6), car.body)
box('pocket', (1.3, .1, .55), (0, -.52, 2.45), car.mats['shirt'], car.body, bevel=.05)

king = Char('king', lin('#f0c49a'), lin('#9e1f2e'), lin('#9e1f2e'), lin('#3a1c2a'), lin('#2a1520'), ['flat', 'yell', 'talk', 'o'], knit=.3)
fur = mat('fur', lin('#f2ece0'), .95, knit=2.0)
box('collar', (2.4, 1.3, .55), (0, 0, 3.95), fur, king.body, bevel=.25)
box('cape', (2.5, .2, 3.4), (0, .62, 2.7), mat('cape', lin('#5e0f1c'), .6, sheen=.8), king.body, bevel=.08)
cyl('crownb', .72, .45, (0, 0, 5.38), gold, king.neck)
for k in range(8):
    a = k / 8 * 2 * math.pi; bpy.ops.mesh.primitive_cone_add(vertices=4, radius1=.16, depth=.5, location=(math.sin(a) * .66, math.cos(a) * .66, 5.82))
    o = bpy.context.object; o.data.materials.append(gold); keep(o, king.neck)
bpy.ops.mesh.primitive_uv_sphere_add(radius=.12, location=(0, -.74, 5.38)); o = bpy.context.object; o.data.materials.append(emissive('ruby', lin('#ff1a40'), 4)); keep(o, king.neck)
king.root.scale = (3.3, 3.3, 3.3); king.root.location = (0, 34, 0)

# ------------------------------------------------------------------ timing (same script as test1)
cuts = [0, 2.6, 4.6, 6.6, 8.4, 10.6, 14.0]
F = lambda t: int(round(t * FPS)) + 1
LINES = [(0.3, 1.56, 'pezzo'), (2.8, 1.43, 'king'), (4.8, 1.11, 'carlton'), (6.9, 1.13, 'pezzo'), (8.7, .96, 'king'), (11.0, 1.64, 'carlton')]
duoY = lambda t: 6 - 8.5 * t / DUR

walk_keys(pez, 1, NF, -1.6, duoY(0), duoY(DUR), calm=True)
walk_keys(car, 1, NF, 1.6, duoY(0) - .3, duoY(DUR) - .3, calm=False, phase=1.3,
          head_fn=lambda t: (0, 0, 70 * D if t > 11.2 else -18 * D if 4.6 <= t < 6.6 else 0))

# king: stands, sways; points + leans in on his shouts
for f in range(1, NF + 1):
    t = (f - 1) / FPS; shout = 2.6 <= t < 4.6 or 8.4 <= t < 10.6
    king.body.rotation_euler = (8 * D if shout else 0, 0, 2 * math.sin(t * 1.5) * D)
    king.shR.rotation_euler = ((-85 + 6 * math.sin(t * 14)) * D if shout else 0, 0, 0)
    king.shL.rotation_euler = (0, 0, -8 * D)
    king.neck.rotation_euler = (-10 * D if shout else 0, 0, 0)
    for o in (king.body, king.shR, king.shL, king.neck): o.keyframe_insert('rotation_euler', frame=f)

def talking(c, base, t0, dur, mouths=('talk', 'talk2')):
    for f in range(F(t0), F(t0 + dur) + 1):
        c.set_face(f, mouths[((f - F(t0)) // 3) % 2])
    c.set_face(F(t0 + dur) + 1, base)

pez.set_face(1, 'flat'); car.set_face(1, 'smile'); king.set_face(1, 'flat')
talking(pez, 'flat', .3, 1.56); talking(pez, 'smirk', 6.9, 1.13)
talking(car, 'smirk', 4.8, 1.11); talking(car, 'grin', 11.0, 1.64)
car.set_face(F(4.6), 'smirk')
talking(king, 'yell', 2.8, 1.43, ('yell', 'talk')); talking(king, 'yell', 8.7, .96, ('yell', 'talk'))
king.set_face(F(10.6), 'o')

# ------------------------------------------------------------------ camera
camd = bpy.data.cameras.new('cam'); cam = bpy.data.objects.new('cam', camd); S.collection.objects.link(cam); S.camera = cam
camd.sensor_fit = 'VERTICAL'; camd.sensor_height = 36
tgt = empty('tgt', (0, 0, 0)); tc_ = cam.constraints.new('TRACK_TO'); tc_.target = tgt; tc_.track_axis = 'TRACK_NEGATIVE_Z'; tc_.up_axis = 'UP_Y'
lens = lambda fov: 18 / math.tan(fov * D / 2)

def shot(t):
    y = duoY(t); i = max(k for k in range(6) if t >= cuts[k])
    if i == 0: return (0, -(17 - .6 * t) + 0, 3.2 + .3 * t), (0, 17, 9), 52, None
    if i == 1: return (0, y + 2.5, 1.0), (0, 34, 14), 60, None
    if i == 2: return (1.0 + .1 * (t - 4.6), y - .3 - 6.6, 5.0), (1.6, y - .3, 4.85), 40, (1.6, y - .3)
    if i == 3: return (-1.0, y - 6.6 + .25 * (t - 6.6), 5.0), (-1.6, y, 4.85), 40, (-1.6, y)
    if i == 4:
        sh = .35 * math.exp(-3 * max(0, t - 8.6)) * math.sin(30 * max(0, t - 8.6))
        return (sh, 16, 5 + sh), (0, 34, 13 + 2 * sh), 54, None
    return (0, y - 11 + .3 * (t - 10.6), 4.2), (0, y + 10, 6), 50, None

for f in range(1, NF + 1):
    t = (f - 1) / FPS; p, l, fov, focus = shot(t)
    cam.location = p; tgt.location = l; camd.lens = lens(fov)
    camd.dof.use_dof = focus is not None; camd.dof.aperture_fstop = 1.8
    if focus: camd.dof.focus_distance = (Vector(p) - Vector((focus[0], focus[1], 4.8))).length
    cam.keyframe_insert('location', frame=f); tgt.keyframe_insert('location', frame=f)
    camd.keyframe_insert('lens', frame=f); camd.dof.keyframe_insert('use_dof', frame=f); camd.dof.keyframe_insert('focus_distance', frame=f)

for ob in bpy.data.objects:  # cuts must be hard: no easing between keys
    ad = ob.animation_data
    if ad and ad.action:
        for fc in getattr(ad.action, 'fcurves', []):
            for kp in fc.keyframe_points: kp.interpolation = 'LINEAR'

# ------------------------------------------------------------------ render settings
res = int(opt.get('res', 540))
S.render.engine = 'CYCLES'; S.cycles.device = 'CPU'
S.cycles.samples = int(opt.get('samples', 24)); S.cycles.use_adaptive_sampling = True; S.cycles.adaptive_threshold = .05
S.cycles.use_denoising = True; S.cycles.denoiser = 'OPENIMAGEDENOISE'
S.cycles.max_bounces = 4; S.cycles.diffuse_bounces = 2; S.cycles.glossy_bounces = 2; S.cycles.transmission_bounces = 2
S.render.use_persistent_data = True
S.render.resolution_x, S.render.resolution_y = res, int(res * 16 / 9)
S.view_settings.view_transform = 'AgX'; S.view_settings.look = 'AgX - Punchy'; S.view_settings.exposure = .4
S.render.image_settings.file_format = 'PNG'

if 'stills' in opt:
    for t in [float(x) for x in opt['stills'].split(',')]:
        S.frame_set(F(t)); S.render.filepath = f'{OUT}/still_{t:05.2f}.png'; bpy.ops.render.render(write_still=True)
else:
    a, b = (int(x) for x in opt.get('frames', f'1-{NF}').split('-'))
    import os
    for f in range(a, b + 1):
        path = f'{OUT}/f{f:04d}.png'
        if os.path.exists(path): continue  # resumable
        S.frame_set(f); S.render.filepath = path; bpy.ops.render.render(write_still=True)
