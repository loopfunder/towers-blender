"""
Viaduct Signal Tower, plot p016, City of Towers in Blender.

A railway signal house carried over its own running line on brick viaduct legs.
Metres, Z up, centred on the plot, street front on -Y, track along X.
build() makes the whole tower in an empty scene: hand-written mesh data plus procedural
PBR swatches (albedo with joint shading, roughness and metal, normal relief).
"""
import bpy
from math import cos, sin, pi, tau, sqrt, floor, hypot
from mathutils import Vector

MATS, TILE = {}, {}
PART = {}


# ---------------------------------------------------------------- surfaces

def noise(i, j, salt=0):
    k = (i * 374761393 + j * 668265263 + salt * 974711) & 0xffffffff
    k = ((k ^ (k >> 13)) * 1274126177) & 0xffffffff
    return ((k ^ (k >> 16)) & 0xffff) / 65535.0


def cloud(u, v, n, salt=0):
    """Value noise that wraps at the tile edge."""
    x, y = u * n, v * n
    i, j = floor(x), floor(y)
    fx, fy = x - i, y - j
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    a = noise(i % n, j % n, salt) * (1 - fx) + noise((i + 1) % n, j % n, salt) * fx
    b = noise(i % n, (j + 1) % n, salt) * (1 - fx) + noise((i + 1) % n, (j + 1) % n, salt) * fx
    return a * (1 - fy) + b * fy - 0.5


def masonry(u, v, courses, across, joint, salt):
    """Return (height, per-stone tone, joint mask) for a running bond."""
    row = floor(v * courses)
    x = u * across + 0.5 * (row % 2)
    col = floor(x)
    dx = min(x - col, col + 1 - x) / across
    dy = min(v * courses - row, row + 1 - v * courses) / courses
    m = min(1.0, max(0.0, 1.35 - min(dx, dy) / joint))
    return 1.0 - m, noise(col % across, row, salt) - 0.5, m


def sample(kind, u, v, i, j):
    """Height 0..1, brightness change and roughness change at one texel."""
    grit = noise(i, j, 3) - 0.5
    soft = cloud(u, v, 4, 5) + 0.5 * cloud(u, v, 11, 6)
    if kind == 'brick':
        h, tone, m = masonry(u, v, 16, 8, 0.0062, 11)
        return h * (0.86 + 0.14 * tone) + 0.05 * grit, 0.34 * tone + 0.16 * soft + 0.07 * grit, 0.08 * m, m
    if kind == 'stone':
        h, tone, m = masonry(u, v, 4, 2, 0.007, 23)
        return h * 0.9 + 0.10 * grit + 0.2 * soft, 0.13 * tone + 0.22 * soft + 0.07 * grit, 0.05 * m, m
    if kind == 'zinc':
        run = cloud(u, v * 0.0 + 0.3, 32, 8) * 0.5 + cloud(u, v, 6, 9)
        return 0.3 * soft, 0.26 * run + 0.10 * soft, 0.22 * run, 0.0
    if kind == 'timber':
        k = floor(u * 6)
        edge = min(u * 6 - k, k + 1 - u * 6)
        m = max(0.0, 1 - edge / 0.06)
        grain = cloud(u, 0.5 * sin(tau * v) * 0.05 + 0.4, 64, 12)
        return (1 - m) + 0.18 * grain, 0.22 * grain + 0.2 * (noise(k, 1, 4) - 0.5) + 0.12 * soft, 0.1 * grain, m
    if kind == 'ballast':
        c = cloud(u, v, 26, 14)
        return 0.5 + c, 0.75 * c + 0.18 * grit, 0.0, max(0.0, -0.5 - 2 * c)
    # painted iron
    return 0.12 * grit + 0.1 * soft, 0.22 * soft + 0.05 * grit, 0.25 * soft, 0.0


def swatch(key, name, rgb, rough, metal, kind, metres, n, relief, joint=None, coat=0.0):
    joint = joint or tuple(0.45 * c for c in rgb)
    col, orm, hgt = [], [], []
    for j in range(n):
        for i in range(n):
            h, tone, dr, m = sample(kind, i / n, j / n, i, j)
            for c, q in zip(rgb, joint):
                t = c * (1 + tone) * (1 - m) + q * (1 + 0.5 * tone) * m
                col.append(round(min(1.0, max(0.0, t)) * 127) / 127)
            col.append(1.0)
            r = round(min(1.0, max(0.05, rough + dr)) * 63) / 63
            orm.extend((1.0, r, metal, 1.0))
            hgt.append(h)
    nrm = []
    for j in range(n):
        for i in range(n):
            dx = (hgt[j * n + (i - 1) % n] - hgt[j * n + (i + 1) % n]) * relief
            dy = (hgt[((j - 1) % n) * n + i] - hgt[((j + 1) % n) * n + i]) * relief
            f = 0.5 / sqrt(1 + dx * dx + dy * dy)
            nrm.extend((round((0.5 + dx * f) * 127) / 127, round((0.5 + dy * f) * 127) / 127, 0.5 + f, 1.0))

    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.use_backface_culling = True
    nt = mat.node_tree
    bs = nt.nodes.get('Principled BSDF')

    def tex(label, px, data):
        im = bpy.data.images.new(name + ' ' + label, width=n, height=n, alpha=False)
        if data:
            im.colorspace_settings.name = 'Non-Color'
        im.pixels.foreach_set(px)
        im.update()
        im.pack()
        node = nt.nodes.new('ShaderNodeTexImage')
        node.image = im
        return node.outputs['Color']

    nt.links.new(tex('albedo', col, False), bs.inputs['Base Color'])
    sep = nt.nodes.new('ShaderNodeSeparateColor')
    nt.links.new(tex('surface', orm, True), sep.inputs[0])
    nt.links.new(sep.outputs[1], bs.inputs['Roughness'])
    nt.links.new(sep.outputs[2], bs.inputs['Metallic'])
    nm = nt.nodes.new('ShaderNodeNormalMap')
    nt.links.new(tex('relief', nrm, True), nm.inputs['Color'])
    nt.links.new(nm.outputs['Normal'], bs.inputs['Normal'])
    if coat:
        bs.inputs['Coat Weight'].default_value = coat
        bs.inputs['Coat Roughness'].default_value = 0.12
    MATS[key], TILE[key] = mat, metres


def plain(key, name, rgb, rough, metal, glow=0.0, coat=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.use_backface_culling = True
    bs = mat.node_tree.nodes.get('Principled BSDF')
    bs.inputs['Base Color'].default_value = (*rgb, 1)
    bs.inputs['Roughness'].default_value = rough
    bs.inputs['Metallic'].default_value = metal
    if glow:
        bs.inputs['Emission Color'].default_value = (*rgb, 1)
        bs.inputs['Emission Strength'].default_value = glow
    if coat:
        bs.inputs['Coat Weight'].default_value = coat
        bs.inputs['Coat Roughness'].default_value = 0.06
    MATS[key], TILE[key] = mat, 1.0


def surfaces():
    # Image colours are sRGB values.
    swatch('brick', 'Red-brown stock brick', (.47, .245, .175), .86, 0, 'brick', 2.0, 256, 1.5, (.40, .37, .33))
    swatch('blue', 'Blue engineering brick', (.235, .245, .27), .55, 0, 'brick', 2.0, 128, 1.2, (.17, .17, .17))
    swatch('stone', 'Weathered gritstone', (.60, .555, .47), .82, 0, 'stone', 2.4, 192, 1.3, (.36, .33, .28))
    swatch('zinc', 'Dull standing-seam zinc', (.40, .455, .49), .42, .8, 'zinc', 3.0, 128, .5)
    swatch('iron', 'Bottle-green painted iron', (.135, .205, .18), .42, .55, 'iron', 1.5, 64, .5)
    swatch('timber', 'Oiled oak joinery', (.42, .285, .18), .62, 0, 'timber', 1.2, 128, 1.0)
    swatch('ballast', 'Track ballast', (.30, .285, .265), .94, 0, 'ballast', 2.2, 128, 2.0)
    plain('glass', 'Dark signal-room glass', (.014, .026, .034), .08, 0, 0, .8)
    plain('steel', 'Worn rail steel', (.34, .31, .29), .3, .95)
    plain('red', 'Signal red enamel', (.38, .02, .014), .35, 0, 0, .4)
    plain('white', 'Enamel white', (.62, .60, .54), .4, 0)
    plain('yellow', 'Signal yellow enamel', (.62, .34, .02), .38, 0, 0, .4)
    plain('lamp', 'Lamp glow', (1.0, .56, .2), .3, 0, 3.0)


# ---------------------------------------------------------------- mesh kit

def begin(name):
    PART.clear()
    PART.update(name=name, pts=[], faces=[], keys=[], uv=[], smooth=[])


def finish(spots=((0, 0, 0, 0),)):
    me = bpy.data.meshes.new(PART['name'])
    me.from_pydata(PART['pts'], [], PART['faces'])
    order = list(dict.fromkeys(PART['keys']))
    for k in order:
        me.materials.append(MATS[k])
    me.polygons.foreach_set('material_index', [order.index(k) for k in PART['keys']])
    me.polygons.foreach_set('use_smooth', PART['smooth'])
    me.uv_layers.new(name='UVMap').data.foreach_set('uv', [c for p in PART['uv'] for c in p])
    me.update()
    for x, y, z, a in spots:
        ob = bpy.data.objects.new(PART['name'], me)
        ob.location, ob.rotation_euler = (x, y, z), (0, 0, a)
        bpy.context.collection.objects.link(ob)
    me.calc_loop_triangles()
    print('%-34s %5d tris x %d' % (PART['name'], len(me.loop_triangles), len(spots)))


def normal_of(p):
    n = Vector((0, 0, 0))
    for a, b in zip(p, list(p[1:]) + [p[0]]):
        n += Vector(a).cross(Vector(b))
    return n.normalized()


def flat_uv(p, key):
    n = normal_of(p)
    if abs(n.z) > .85:
        return [(q[0] / TILE[key], q[1] / TILE[key]) for q in p]
    t = Vector((-n.y, n.x, 0)).normalized()
    w = n.cross(t)
    return [(t.dot(Vector(q)) / TILE[key], w.dot(Vector(q)) / TILE[key]) for q in p]


def face(key, p, out=None, uv=None):
    """One flat polygon, turned so that its normal agrees with `out`."""
    p = [tuple(q) for q in p]
    if out is not None and normal_of(p).dot(Vector(out)) < 0:
        p.reverse()
        if uv:
            uv = list(reversed(uv))
    o = len(PART['pts'])
    PART['pts'].extend(p)
    PART['faces'].append(tuple(range(o, o + len(p))))
    PART['keys'].append(key)
    PART['uv'].extend([(a / TILE[key], b / TILE[key]) for a, b in uv] if uv else flat_uv(p, key))
    PART['smooth'].append(False)


def loft(key, rings, caps=(True, True), smooth=False, turned=False):
    """Skin matching closed sections. The signed volume fixes the winding."""
    n = len(rings[0])
    quads = [(k, i) for k in range(len(rings) - 1) for i in range(n)]
    lids = [list(reversed(rings[0])), list(rings[-1])]
    c = sum((Vector(p) for r in rings for p in r), Vector((0, 0, 0))) / (n * len(rings))
    vol = 0
    for poly in [[rings[k][i], rings[k][(i + 1) % n], rings[k + 1][(i + 1) % n], rings[k + 1][i]] for k, i in quads] + lids:
        q = [Vector(p) - c for p in poly]
        for a in range(1, len(q) - 1):
            vol += q[0].dot(q[a].cross(q[a + 1]))
    flip = vol < 0
    if smooth or turned:
        o = len(PART['pts'])
        PART['pts'].extend(tuple(p) for r in rings for p in r)
        big = max(rings, key=lambda r: (Vector(r[0]) - Vector(r[1])).length)
        u = [0.0]
        for i in range(n):
            u.append(u[-1] + (Vector(big[i]) - Vector(big[(i + 1) % n])).length)
        v = [rings[0][0][2]]
        for a, b in zip(rings, rings[1:]):
            v.append(v[-1] + (Vector(a[0]) - Vector(b[0])).length)
        for k, i in quads:
            j = (i + 1) % n
            f = [o + k * n + i, o + k * n + j, o + (k + 1) * n + j, o + (k + 1) * n + i]
            t = [(u[i], v[k]), (u[i + 1], v[k]), (u[i + 1], v[k + 1]), (u[i], v[k + 1])]
            if flip:
                f.reverse()
                t.reverse()
            PART['faces'].append(tuple(f))
            PART['keys'].append(key)
            PART['uv'].extend((a / TILE[key], b / TILE[key]) for a, b in t)
            PART['smooth'].append(smooth)
    else:
        for k, i in quads:
            q = [rings[k][i], rings[k][(i + 1) % n], rings[k + 1][(i + 1) % n], rings[k + 1][i]]
            face(key, list(reversed(q)) if flip else q)
    for lid, want in zip(lids, caps):
        if want:
            face(key, list(reversed(lid)) if flip else lid)


def rect(x0, x1, y0, y1, cut=0.0):
    if not cut:
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    c = cut
    return [(x0 + c, y0), (x1 - c, y0), (x1, y0 + c), (x1, y1 - c), (x1 - c, y1), (x0 + c, y1), (x0, y1 - c), (x0, y0 + c)]


def grow(poly, d):
    """Offset a CCW outline by d with mitred corners."""
    out = []
    n = len(poly)
    for i in range(n):
        a, b, c = Vector(poly[i - 1]), Vector(poly[i]), Vector(poly[(i + 1) % n])
        e, f = (b - a).normalized(), (c - b).normalized()
        m, k = Vector((e.y, -e.x)), Vector((f.y, -f.x))
        s = (m + k) / (1 + m.dot(k))
        out.append((b.x + d * s.x, b.y + d * s.y))
    return out


def storey(key, poly, profile, caps=(True, True)):
    """Stack one outline through (offset, height) pairs."""
    loft(key, [[(x, y, z) for x, y in grow(poly, d)] for d, z in profile], caps)


def band(key, poly, prof):
    """Run an (offset, height) profile right round an outline.

    The profile climbs from inside the wall and returns to it; the hidden back is left out."""
    loops = [[(x, y, z) for x, y in grow(poly, d)] for d, z in prof]
    n = len(poly)
    for a in range(len(prof) - 1):
        b = a + 1
        nd, nz = prof[b][1] - prof[a][1], prof[a][0] - prof[b][0]
        for i in range(n):
            j = (i + 1) % n
            e = (Vector(poly[j]) - Vector(poly[i])).normalized()
            face(key, [loops[a][i], loops[a][j], loops[b][j], loops[b][i]], (e.y * nd, -e.x * nd, nz))


def box(key, x, y, z, w, d, h, ang=0.0, cut=0.0, top=0.0, caps=(True, True)):
    """Box centred in plan, with chamfered arrises (cut) and a chamfered top."""
    ca, sa = cos(ang), sin(ang)
    levels = [(0, 0), (0, h)] if not top else [(0, 0), (0, h - top), (-top, h)]
    base = rect(-w / 2, w / 2, -d / 2, d / 2, cut)
    loft(key, [[(x + a * ca - b * sa, y + a * sa + b * ca, z + t) for a, b in (grow(base, o) if o else base)]
               for o, t in levels], caps)


def turn(key, x, y, prof, n=12, smooth=True, caps=(True, True)):
    loft(key, [[(x + r * cos(tau * i / n), y + r * sin(tau * i / n), z) for i in range(n)] for r, z in prof],
         caps, smooth, True)


def sweep(key, path, r, n=6, smooth=True, squash=1.0, caps=(True, True), up=(0, 0, 1)):
    """Carry a round, square or strap section along a polyline."""
    P = [Vector(p) for p in path]
    rings = []
    for i, p in enumerate(P):
        t = (P[min(i + 1, len(P) - 1)] - P[max(i - 1, 0)]).normalized()
        ref = Vector(up) if abs(t.dot(Vector(up))) < .95 else Vector((1, 0, 0))
        s = t.cross(ref).normalized()
        w = s.cross(t)
        rings.append([tuple(p + r * squash * cos(tau * (k + .5) / n) * s + r * sin(tau * (k + .5) / n) * w) for k in range(n)])
    loft(key, rings, caps, smooth and n > 4, True)


def frame(side, off):
    """Wall frames. side 0..3 = facing -Y, +X, +Y, -X. Maps (u, depth inward, z)."""
    a = side * pi / 2
    ca, sa = round(cos(a)), round(sin(a))

    def at(u, d, z):
        y = -off + d
        return (u * ca - y * sa, u * sa + y * ca, z)
    return at, (sa, -ca, 0), (ca, sa, 0)


def wall(key, side, off, u0, u1, z0, z1, holes=(), seg=14, lining=None):
    """Flat wall with arched holes. hole = (centre, half width, sill, spring, rise, depth, back key)."""
    at, out, along = frame(side, off)
    x = u0
    for c, hw, sill, spring, rise, depth, back in sorted(holes):
        if c - hw > x + 1e-6:
            face(key, [at(x, 0, z0), at(c - hw, 0, z0), at(c - hw, 0, z1), at(x, 0, z1)], out)
        if sill > z0 + 1e-6:
            face(key, [at(c - hw, 0, z0), at(c + hw, 0, z0), at(c + hw, 0, sill), at(c - hw, 0, sill)], out)
        arc = [(c - hw * cos(pi * k / seg), spring + rise * sin(pi * k / seg)) for k in range(seg + 1)]
        for a, b in zip(arc, arc[1:]):
            face(key, [at(a[0], 0, a[1]), at(b[0], 0, b[1]), at(b[0], 0, z1), at(a[0], 0, z1)], out)
        if depth:
            line = [(c - hw, sill)] + arc + [(c + hw, sill)]
            run = sill
            for a, b in zip(line, line[1:]):
                step = hypot(b[0] - a[0], b[1] - a[1])
                mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                aim = Vector(at(c, 0, min(spring, mid[1]) if mid[1] < spring else spring)) - Vector(at(mid[0], 0, mid[1]))
                face(lining or key, [at(a[0], 0, a[1]), at(b[0], 0, b[1]), at(b[0], depth, b[1]), at(a[0], depth, a[1])],
                     aim, [(0, run), (0, run + step), (depth, run + step), (depth, run)])
                run += step
            if sill > z0 + 1e-6:
                face(lining or key, [at(c - hw, 0, sill), at(c + hw, 0, sill), at(c + hw, depth, sill), at(c - hw, depth, sill)], (0, 0, 1))
            if back:
                face(back, [at(u, depth, z) for u, z in line], out)
        x = c + hw
    if u1 > x + 1e-6:
        face(key, [at(x, 0, z0), at(u1, 0, z0), at(u1, 0, z1), at(x, 0, z1)], out)


def voussoirs(side, off, c, hw, spring, rise, n, deep, keys=('stone', 'blue')):
    """Separate arch stones, alternate ones standing prouder, with a tall keystone."""
    at, out, along = frame(side, off)
    lip = .006 if hw > 1 else .035
    for k in range(n):
        mid = k == n // 2
        a, b = pi * k / n, pi * (k + 1) / n
        r = deep * (1.35 if mid else 1.0)
        p = .17 if mid else (.12 if k % 2 == 0 else .075)
        sec = [(c - (hw + e) * cos(t), spring + (rise + e) * sin(t)) for t, e in ((a, lip), (b, lip), (b, r), (a, r))]
        if k % 2 == 0 or mid:
            loft(keys[k % 2], [[at(u, d, z) for u, z in sec] for d in (.05, -p)], (False, True))
            continue
        # The recessed stones are gripped by their neighbours: only front, soffit and back show.
        face(keys[1], [at(u, -p, z) for u, z in sec], out)
        for i, sign in ((0, -1), (2, 1)):
            q = sec[i:i + 2]
            m = (a + b) / 2
            aim = Vector(along) * (-cos(m) * sign) + Vector((0, 0, sin(m) * sign))
            face(keys[1], [at(q[0][0], .05, q[0][1]), at(q[1][0], .05, q[1][1]), at(q[1][0], -p, q[1][1]), at(q[0][0], -p, q[0][1])], aim)


# ---------------------------------------------------------------- the building

DECK = 9.2
FLOOR = 17.45
SPRING = 5.0
ROOM = [(-5.3, -3.4), (-4.0, -4.7), (-2.2, -4.7), (-1.5, -5.4), (1.5, -5.4), (2.2, -4.7), (4.0, -4.7), (5.3, -3.4),
        (5.3, 3.4), (4.0, 4.7), (2.2, 4.7), (1.5, 5.4), (-1.5, 5.4), (-2.2, 4.7), (-4.0, 4.7), (-5.3, 3.4)]
WALK = rect(-6.5, 6.5, -6.2, 6.2, 1.7)
STAIR = (7.75, -5.95)


def ground():
    begin('Stepped gritstone plinth')
    storey('stone', rect(-14.2, 14.2, -9.0, 9.0, .7), [(0, 0), (0, .24), (-.05, .3)])
    storey('stone', rect(-13.95, 13.95, -8.3, 8.3, .7), [(0, .27), (0, .54), (-.05, .6)], (False, True))
    # Sett paving through the street arch.
    box('blue', 0, 0, .55, 5.2, 16.1, .11, top=.03, caps=(False, True))
    finish()


def viaduct():
    begin('Viaduct side arches')
    for s, o in ((0, 3.4), (2, 3.4)):
        for m in (-1, 1):
            c = 8.6 * m
            lo, hi = (5.1, 13.6) if m > 0 else (-13.6, -5.1)
            wall('brick', s, o, lo, hi, .55, DECK, [(c, 3.0, .55, SPRING, 3.0, 6.8 if s == 0 else 0, None)], 13, 'brick')
            voussoirs(s, o, c, 3.0, SPRING, 3.0, 13, .5)
    for s in (1, 3):
        wall('brick', s, 13.6, -3.4, 3.4, .55, DECK, [(0, 1.7, 2.3, 5.2, 1.7, .4, 'blue')], 9)
        voussoirs(s, 13.6, 0, 1.7, 5.2, 1.7, 9, .36)
        at = frame(s, 13.6)[0]
        x, y, z = at(0, .1, 2.12)
        box('stone', x, y, z, .55, 3.9, .22, top=.05)
    finish()

    begin('Centre legs over the street')
    for s in (0, 2):
        wall('brick', s, 4.5, -5.2, 5.2, .55, DECK, [(0, 3.2, .55, SPRING, 3.2, 9.0 if s == 0 else 0, None)], 15, 'brick')
        voussoirs(s, 4.5, 0, 3.2, SPRING, 3.2, 15, .56)
    for s in (1, 3):
        for a, b in ((-4.5, -3.3), (3.3, 4.5)):
            wall('brick', s, 5.2, a, b, .55, DECK)
    finish()

    begin('Pier footings and imposts')
    for x0, x1, y1 in ((3.2, 5.55, 4.5), (11.6, 13.6, 3.4), (-5.55, -3.2, 4.5), (-13.6, -11.6, 3.4)):
        p = rect(x0, x1, -y1, y1)
        storey('stone', p, [(.16, .55), (.16, 1.35), (.03, 1.6)], (False, True))
        storey('stone', p, [(.03, 4.62), (.13, 4.74), (.13, 4.94), (.03, 5.0)])
    finish()

    begin('Buttresses and deck cornice')
    for x in (-12.6, 12.6):
        for m in (-1, 1):
            box('brick', x, 3.5 * m, .55, 1.15, .75, 9.9, caps=(False, False))
            storey('stone', rect(x - .575, x + .575, 3.5 * m - .375, 3.5 * m + .375),
                   [(.13, .55), (.13, 1.42), (-.01, 1.66)], (False, False))
            storey('stone', rect(x - .57, x + .57, 3.5 * m - .37, 3.5 * m + .37),
                   [(.0, 10.4), (.12, 10.5), (.12, 10.68), (-.3, 11.0)])
    for m in (-1, 1):
        for x in (-8.7, 8.7):
            box('stone', x, 3.4 * m, 8.88, 7.4, .56, .3, top=.07)
        # Weathered shoulder where the legs narrow to the tower.
        loft('stone', [[(a, b * m, z) for a, b in ((-w, d), (w, d), (w, 2.2), (-w, 2.2))]
                       for w, d, z in ((5.2, 4.5, 8.84), (5.36, 4.66, 8.96), (5.36, 4.66, 9.2), (4.62, 4.32, 9.62))])
    finish()


def railway():
    begin('Parapets and permanent way')
    box('stone', 0, 0, 9.02, 27.34, 6.78, .2)
    for x0, x1, m in ((-12.1, -5.0, -1), (8.75, 12.1, -1), (-12.1, -5.0, 1), (5.0, 12.1, 1)):
        c, w = (x0 + x1) / 2, x1 - x0
        box('brick', c, 3.28 * m, 9.15, w, .34, 1.12)
        box('stone', c, 3.28 * m, 10.24, w, .5, .2, top=.08)
    box('stone', 8.75, -3.28, 9.15, .5, .5, 1.45, top=.15)
    loft('ballast', [[(x, y, z) for y, z in ((-1.95, 9.18), (1.95, 9.18), (1.5, 9.46), (-1.5, 9.46))] for x in (-13.5, 13.5)])
    n = 22
    for i in range(n):
        box('timber', -13.1 + 26.2 * i / (n - 1), 0, 9.4, .26, 2.5, .17, caps=(False, True))
    rail = [(-.07, 0), (.07, 0), (.07, .025), (.02, .05), (.035, .11), (.035, .15), (-.035, .15), (-.035, .11), (-.02, .05), (-.07, .025)]
    for y in (-.755, .755):
        loft('steel', [[(x, y + a, 9.565 + b) for a, b in rail] for x in (-13.55, 13.55)])
    finish()


def shaft():
    begin('Brick tower and track portal')
    lights = [(c, .55, 10.9, 12.95, .55, .32, 'glass') for c in (-2.75, 0, 2.75)]
    for s in (0, 2):
        wall('brick', s, 4.3, -4.6, 4.6, 9.1, 16.5, lights, 8)
        at = frame(s, 4.3)[0]
        turned = s * pi / 2
        for c, hw, sill, spring, rise, d, k in lights:
            voussoirs(s, 4.3, c, hw, spring, rise, 5, .26)
            x, y, z = at(c, -.02, sill - .16)
            box('stone', x, y, z, 1.5, .4, .2, turned, top=.05)
            x, y, z = at(c, .27, sill)
            box('timber', x, y, z, .07, .09, 2.66, turned, .02, caps=(False, False))
            for h in (.98, 2.03):
                x, y, z = at(c, .27, sill + h)
                box('timber', x, y, z, 1.12, .07, .06, turned)
    for s in (1, 3):
        wall('brick', s, 4.6, -4.3, 4.3, 9.1, 16.5, [(0, 1.9, 9.1, 12.4, 1.9, 9.2 if s == 1 else 0, None)], 13, 'blue')
        voussoirs(s, 4.6, 0, 1.9, 12.4, 1.9, 13, .42)
    body = rect(-4.6, 4.6, -4.3, 4.3)
    band('stone', body, [(-.05, 14.52), (.1, 14.6), (.1, 14.76), (-.05, 14.86)])
    band('blue', body, [(-.05, 16.0), (.14, 16.0), (.14, 16.25), (.3, 16.25), (.3, 16.5), (.48, 16.5), (.48, 17.1), (-.05, 17.1)])
    finish()

    begin('Tower clock')
    y = -4.3
    for r0, r1, d0, d1, key in ((.70, .70, .06, -.13, 'iron'), (.58, .58, 0, -.16, 'white')):
        loft(key, [[(r * cos(tau * k / 20), y + d, 15.42 + r * sin(tau * k / 20)) for k in range(20)]
                   for r, d in ((r0, d0), (r1, d1))], (False, True))
    for k in range(12):
        a = tau * k / 12
        c, s = cos(a), sin(a)
        q = .035 if k % 3 == 0 else .018
        loft('iron', [[(r * c + t * s, y + d, 15.42 + r * s - t * c) for r, t in ((.42, -q), (.53, -q), (.53, q), (.42, q))]
                      for d in (-.15, -.175)], (False, True))
    for a, l, q in ((pi / 2 - tau * 10.15 / 12, .3, .03), (pi / 2 - tau * 9 / 60, .46, .02)):
        c, s = cos(a), sin(a)
        loft('iron', [[(r * c + t * s, y + d, 15.42 + r * s - t * c) for r, t in ((-.08, -q), (l, -q * .5), (l, q * .5), (-.08, q))]
                      for d in (-.15, -.19)], (False, True))
    finish()


def gallery():
    begin('Cantilever walkway')
    storey('iron', WALK, [(-.12, 17.02), (0, 17.12), (0, 17.38), (-.04, 17.42)])
    storey('timber', WALK, [(-.12, 17.4), (-.12, FLOOR)], (False, True))
    finish()

    begin('Curved iron bracket')
    # Local frame: wall at y = 0, reaching out to -Y.
    arc = [(0, -1.62 + 1.62 * cos(pi / 2 * k / 5), 15.0 + 2.06 * sin(pi / 2 * k / 5)) for k in range(6)]
    sweep('iron', arc, .085, 4, False, caps=(False, False))
    sweep('iron', [(0, .06, 14.9), (0, -.05, 17.06)], .09, 4, False, caps=(True, False))
    sweep('iron', [(0, -.05, 16.35), (0, -.62, 16.63)], .05, 4, False, caps=(False, False))
    spots = []
    for u in (-4.2, -1.45, 1.45, 4.2):
        spots += [(u, -4.32, 0, 0), (-u, 4.32, 0, pi)]
    for u in (-3.3, 3.3):
        spots += [(4.62, u, 0, pi / 2), (-4.62, -u, 0, -pi / 2)]
    finish(spots)

    begin('Gallery railing')
    line = grow(WALK, -.14)
    gate = 2          # the stair lands on the chamfer after this corner
    for i in range(len(line)):
        a, b = Vector(line[i]), Vector(line[(i + 1) % len(line)])
        if i == 1:
            continue
        m = max(2, round((b - a).length / 1.0))
        for k in range(m + 1):
            if k == m and i != 0:
                continue
            p = a.lerp(b, k / m)
            sweep('iron', [(p.x, p.y, FLOOR - .03), (p.x, p.y, FLOOR + 1.08)], .04, 4, False, caps=(False, False))
        for h, r in ((1.08, .05), (.72, .026), (.38, .026)):
            sweep('iron', [(a.x, a.y, FLOOR + h), (b.x, b.y, FLOOR + h)], r, 4, False, caps=(False, False))
    finish()


def signal_room():
    begin('Signal room dado and sill')
    storey('brick', ROOM, [(0, FLOOR - .04), (0, 18.4)], (False, True))
    band('stone', ROOM, [(-.2, 18.38), (.09, 18.38), (.09, 18.5), (-.02, 18.58), (-.2, 18.58)])
    band('blue', ROOM, [(-.05, FLOOR - .02), (.05, FLOOR - .02), (.05, 17.72), (-.05, 17.76)])
    finish()

    begin('Wrap-around glazing')
    storey('glass', grow(ROOM, -.14), [(0, 18.5), (0, 21.5)], (False, False))
    band('timber', ROOM, [(-.2, 21.32), (.03, 21.32), (.06, 21.42), (.06, 21.8), (-.2, 21.8)])
    ring = grow(ROOM, -.07)
    for i in range(len(ring)):
        a, b = Vector(ring[i]), Vector(ring[(i + 1) % len(ring)])
        d = b - a
        ang = Vector((1, 0)).angle_signed(d) * -1
        box('timber', a.x, a.y, 18.54, .2, .2, 2.82, ang, .055, caps=(False, False))
        m = max(1, round(d.length / 1.0))
        for k in range(1, m):
            p = a.lerp(b, k / m)
            box('timber', p.x, p.y, 18.54, .1, .15, 2.82, ang, .035, caps=(False, False))
        for z, h in ((18.56, .1), (20.45, .09)):
            t = d.normalized()
            sec = [(.065, 0), (-.065, 0), (-.065, h), (.065, h)]
            loft('timber', [[(q.x - t.y * w, q.y + t.x * w, z + v) for w, v in sec] for q in (a, b)], (False, False))
    finish()

    begin('Gallery door')
    box('timber', 5.29, -2.55, FLOOR - .03, .16, 1.15, 2.5)
    box('iron', 5.36, -2.55, 19.88, .5, 1.45, .09, top=.03)
    box('glass', 5.33, -2.55, 18.75, .12, .72, .95)
    box('steel', 5.4, -2.13, 18.42, .12, .05, .16)
    finish()


EAVE = ((6.95, 6.6, 21.72), (5.7, 5.35, 22.5), (1.5, 0.0, 26.1))


def roof():
    begin('Hipped zinc roof')
    lv = EAVE
    r = [[(-x, -y, z), (x, -y, z), (x, y, z), (-x, y, z)] for x, y, z in lv]
    for a, b in zip(r, r[1:]):
        for i in range(4):
            j = (i + 1) % 4
            q = [a[i], a[j], b[j], b[i]]
            if (Vector(b[i]) - Vector(b[j])).length < 1e-6:
                q = q[:3]
            c = [(q[0][k] + q[1][k]) / 2 for k in range(2)]
            face('zinc', q, (c[0], c[1], 8))
    eave = rect(-6.95, 6.95, -6.6, 6.6)
    band('iron', eave, [(-.02, 21.5), (.05, 21.5), (.14, 21.58), (.15, 21.75), (-.03, 21.75)])
    # Boarded soffit, rising from the gutter board to the head of the glazing.
    lo, hi = [[(x, y, z) for x, y in grow(eave, d)] for d, z in ((.045, 21.497), (-2.5, 21.8))]
    for i in range(4):
        j = (i + 1) % 4
        face('timber', [lo[i], lo[j], hi[j], hi[i]], (0, 0, -1))

    def rib(p, side):
        """Folded seam standing on a slope; three visible faces."""
        p = [Vector(q) for q in p]
        for a, b in zip(p, p[1:]):
            t = (b - a).normalized()
            s = Vector((1, 0, 0)) if side else Vector((0, 1, 0))
            n = s.cross(t)
            n = n if n.z > 0 else -n
            w, lo, hi = s * .028, n * -.02, n * .085
            face('zinc', [a + w + lo, b + w + lo, b + w + hi, a + w + hi], s)
            face('zinc', [a - w + lo, b - w + lo, b - w + hi, a - w + hi], -s)
            face('zinc', [a - w + hi, b - w + hi, b + w + hi, a + w + hi], n)

    for side in (0, 1):
        # side 1: slopes facing +-Y, seams at constant x. side 0: slopes facing +-X.
        e = [(l[0], l[1], l[2]) if side else (l[1], l[0], l[2]) for l in lv]
        count = 10 if side else 9
        for k in range(-count, count + 1):
            u = k * .67
            path = []
            for a, b in zip(e, e[1:]):
                if abs(u) >= a[0] - .05:
                    break
                t = 1.0 if abs(u) <= b[0] else (a[0] - abs(u)) / (a[0] - b[0])
                if not path:
                    path.append((a[1], a[2]))
                path.append((a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t))
                if t < 1:
                    break
            for m in (-1, 1):
                if len(path) > 1:
                    rib([(u, m * v, z) if side else (m * v, u, z) for v, z in path], side)
    for a in (-1, 1):
        for b in (-1, 1):
            sweep('zinc', [(a * x, b * y, z + .04) for x, y, z in lv], .1, 6)
    sweep('zinc', [(-1.6, 0, 26.14), (1.6, 0, 26.14)], .12, 6)
    finish()

    begin('Ridge ventilator and vane')
    core = rect(-1.05, 1.05, -.55, .55)
    storey('timber', core, [(0, 25.3), (0, 27.0)], (False, False))
    for i in range(4):
        z = 26.05 + i * .23
        band('zinc', core, [(-.02, z + .09), (.12, z), (.12, z + .03), (-.02, z + .13)])
    loft('zinc', [[(-x, -y, z), (x, -y, z), (x, y, z), (-x, y, z)] for x, y, z in
                  ((1.4, .9, 26.98), (1.4, .9, 27.06), (.9, .45, 27.36), (.12, .1, 27.95))])
    turn('iron', 0, 0, [(.13, 27.85), (.17, 28.02), (.05, 28.16), (.045, 28.7), (.12, 28.8), (.12, 28.88), (.035, 28.98), (.02, 30.0)], 8)
    sweep('iron', [(-.75, 0, 29.35), (.75, 0, 29.35)], .03, 4, False)
    loft('iron', [[(x, y, z) for x, z in ((.62, 29.2), (1.02, 29.35), (.62, 29.5))] for y in (-.03, .03)])
    loft('iron', [[(x, y, z) for x, z in ((-1.0, 29.17), (-.55, 29.27), (-.55, 29.43), (-1.0, 29.53), (-.84, 29.35))] for y in (-.03, .03)])
    finish()

    begin('Stove chimney')
    box('brick', -3.3, 2.7, 22.6, 1.25, .95, 4.4)
    stack = rect(-3.925, -2.675, 2.225, 3.175)
    band('blue', stack, [(-.05, 26.3), (.08, 26.3), (.08, 26.46), (.16, 26.46), (.16, 26.62), (-.05, 26.62)])
    storey('stone', stack, [(.1, 26.95), (.1, 27.08), (-.1, 27.2)])
    for x in (-3.6, -3.0):
        turn('blue', x, 2.7, [(.2, 27.12), (.15, 27.65), (.21, 27.72), (.21, 27.84), (.12, 27.84), (.12, 27.7)], 8)
    storey('zinc', stack, [(.12, 23.2), (.05, 25.0)], (False, False))
    finish()


def stair():
    begin('Helical iron stair')
    cx, cy = STAIR
    turn('iron', cx, cy, [(.32, .55), (.32, .75), (.13, .95), (.13, 18.45), (.2, 18.55), (.0601, 18.85)], 8)
    steps, z0 = 72, .6
    rise = (FLOOR - z0) / steps
    # The last tread meets the walkway, which lies in direction `land`.
    land = pi * .80
    da = tau / 15
    first = land - da * steps
    pts = []
    for k in range(steps):
        a = first + da * (k + .5)
        z = z0 + rise * (k + 1)
        w = da * .56
        sec = [(cx + r * cos(a + s * q), cy + r * sin(a + s * q)) for r, s, q in ((.1, -1, .9), (1.42, -1, w), (1.42, 1, w), (.1, 1, .9))]
        low, top = [[(x, y, z + t) for x, y in sec] for t in (-.07, 0)]
        face('iron', top, (0, 0, 1))
        face('iron', low, (0, 0, -1))
        for i, way in ((0, -1), (1, 0), (2, 1)):
            face('iron', [low[i], low[i + 1], top[i + 1], top[i]],
                 (cos(a) - 9 * way * sin(a), sin(a) + 9 * way * cos(a), 0))
        if k % 2 == 0:
            x, y = cx + 1.4 * cos(a), cy + 1.4 * sin(a)
            sweep('iron', [(x, y, z - .15), (x, y, z + 1.0)], .026, 4, False, caps=(False, False))
    for lift, r in ((1.0, .045),):
        path = []
        for k in range(steps + 1):
            a = first + da * k
            path.append((cx + 1.4 * cos(a), cy + 1.4 * sin(a), z0 + rise * (k + .5) + lift))
        sweep('iron', path, r, 4, False)
    # Landing to the gallery, landing to the track, and ties to the masonry.
    top = [(6.75, -4.35), (5.3, -5.6), (6.65, -6.8), (7.75, -5.95)]
    loft('iron', [[(x, y, z) for x, y in top] for z in (17.28, 17.43)])
    for a, b in ((top[1], top[2]),):
        for h, r in ((1.08, .05), (.55, .026)):
            sweep('iron', [(a[0], a[1], FLOOR + h), (b[0], b[1], FLOOR + h)], r, 4, False)
        for q in (0, .5, 1):
            x, y = a[0] + (b[0] - a[0]) * q, a[1] + (b[1] - a[1]) * q
            sweep('iron', [(x, y, 17.38), (x, y, FLOOR + 1.08)], .04, 4, False, caps=(False, False))
    box('iron', 7.55, -3.95, 9.1, 1.2, 1.9, .13)
    for x in (6.98, 8.12):
        sweep('iron', [(x, -4.75, 10.25), (x, -3.2, 10.25)], .04, 4, False)
        for y in (-4.7, -3.95, -3.25):
            sweep('iron', [(x, y, 9.15), (x, y, 10.25)], .035, 4, False, caps=(False, False))
    for z in (4.4, 8.6):
        sweep('iron', [(cx, cy, z), (5.1, -4.4, z)], .07, 4, False)
    sweep('iron', [(cx, cy, 13.2), (4.5, -4.2, 13.2)], .07, 4, False)
    finish()


def semaphore():
    begin('Semaphore signal')
    x, y = -9.3, -2.65
    box('stone', x, y, 9.15, .9, .9, .4, top=.1)
    loft('white', [[(x + a * w, y + b * w, z) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))] for w, z in ((.17, 9.5), (.09, 20.3))])
    loft('iron', [[(x + a * w, y + b * w, z) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))] for w, z in ((.2, 9.5), (.19, 11.0))])
    turn('iron', x, y, [(.15, 20.25), (.15, 20.35), (.05, 20.45), (.13, 20.62), (.13, 20.72), (.02, 21.3)], 8)
    for z, key, tilt in ((18.9, 'red', -.62), (16.7, 'yellow', 0.0)):
        ca, sa = cos(tilt), sin(tilt)

        def arm(p, d0, d1, k):
            loft(k, [[(x + d, y - (u * ca - w * sa), z + u * sa + w * ca) for u, w in p] for d in (d0, d1)])
        tail = [(.1, -.15), (1.95, -.2), (1.95, .2), (.1, .15)] if key == 'red' else \
               [(.1, -.15), (1.95, -.2), (1.72, 0), (1.95, .2), (.1, .15)]
        arm(tail, .13, .18, key)
        arm([(1.35, -.183), (1.55, -.19), (1.55, .19), (1.35, .183)], .12, .19, 'white' if key == 'red' else 'iron')
        arm([(-.62, -.26), (.2, -.13), (.2, .13), (-.62, .26)], .06, .14, 'iron')
        arm([(-.54, -.19), (-.3, -.15), (-.3, -.02), (-.54, -.02)], .05, .16, 'red' if key == 'red' else 'yellow')
        arm([(-.54, .02), (-.3, .02), (-.3, .15), (-.54, .19)], .05, .16, 'glass')
        box('iron', x + .02, y + .38, z - .2, .22, .24, .42, top=.08)
        box('iron', x, y + .2, z - .24, .1, .4, .08)
    for s in (-.18, .18):
        sweep('iron', [(x - .5, y + s, 9.2), (x - .28, y + s, 19.6)], .026, 4, False, caps=(False, False))
    for i in range(16):
        t = (i + 1) / 17
        q = x - .5 + .22 * t
        sweep('iron', [(q, y - .19, 9.2 + 10.4 * t), (q, y + .19, 9.2 + 10.4 * t)], .018, 3, False, caps=(False, False))
    for z in (12.5, 15.6, 19.4):
        t = (z - 9.2) / 10.4
        for s in (-.18, .18):
            sweep('iron', [(x - .5 + .22 * t, y + s, z), (x, y + s * .3, z)], .022, 3, False, caps=(False, False))
    finish()


def street():
    begin('Workshop in the railway arch')
    y = -2.5
    c = -8.6
    box('timber', c, y, .55, 6.2, .22, 4.5)
    box('timber', c, y - .06, 4.86, 6.1, .42, .24, top=.06)
    fan = [(c - 3.04 * cos(pi * k / 16), 5.04 + 3.0 * sin(pi * k / 16)) for k in range(17)]
    loft('glass', [[(u, y + d, z) for u, z in fan] for d in (-.05, .05)])
    for k in range(1, 6):
        a = pi * k / 6
        sweep('timber', [(c + .8 * cos(a), y, 5.05 + .8 * sin(a)), (c + 3.02 * cos(a), y, 5.05 + 3.02 * sin(a))], .085, 4, False)
    for r in (.8, 1.95):
        sweep('timber', [(c + r * cos(pi * k / 9), y, 5.05 + r * sin(pi * k / 9)) for k in range(10)], .1, 4, False, up=(0, 1, 0))
    for m in (-1, 1):
        box('timber', c + .78 * m, y - .13, .58, 1.46, .12, 3.6)
        box('glass', c + .78 * m, y - .17, 2.7, .95, .1, 1.15)
        box('timber', c + .78 * m, y - .2, 2.65, .07, .12, 1.25)
        box('timber', c + .78 * m, y - .19, 3.22, 1.05, .12, .07)
        for z in (.95, 2.2):
            box('iron', c + .92 * m, y - .2, z, 1.1, .06, .1)
        box('steel', c + .13 * m, y - .22, 1.7, .05, .12, .4)
        box('timber', c + 2.3 * m, y - .12, 1.5, 1.2, .14, 2.5)
        box('glass', c + 2.3 * m, y - .16, 1.62, 1.0, .12, 2.26)
        box('timber', c + 2.3 * m, y - .19, 1.6, .06, .12, 2.3)
        box('timber', c + 2.3 * m, y - .18, 2.72, 1.04, .12, .06)
        box('stone', c + 2.3 * m, y - .16, 1.34, 1.4, .34, .18, top=.05)
    finish()

    begin('Signalman entrance')
    x = -4.2
    wall('stone', 0, 4.98, x - .85, x + .85, .55, 3.7, [(x, .5, .85, 2.55, .5, .24, 'timber')], 10)
    for m in (-1, 1):
        face('stone', [(x + .85 * m, a, b) for a, b in ((-4.98, .55), (-4.4, .55), (-4.4, 3.7), (-4.98, 3.7))], (m, 0, 0))
    loft('stone', [[(u, v, z) for u, z in ((x - 1.02, 3.66), (x + 1.02, 3.66), (x + 1.02, 3.84), (x, 4.36), (x - 1.02, 3.84))] for v in (-5.12, -4.42)])
    box('stone', x, -5.2, .55, 1.6, .9, .16, top=.03)
    box('stone', x, -5.08, .55, 1.3, .55, .31, top=.03)
    box('iron', x + .33, -4.76, 1.65, .06, .1, .26)
    box('glass', x, -4.745, 2.2, .5, .06, .42)
    finish()

    begin('Platform lamp')
    turn('iron', 0, 0, [(.24, .55), (.24, .8), (.1, 1.0), (.065, 1.5), (.05, 3.7), (.1, 3.78), (.13, 3.9)], 6, True, (False, True))
    sweep('iron', [(-.4, 0, 3.55), (.4, 0, 3.55)], .03, 4, False)
    loft('lamp', [[(a * w, b * w, z) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))] for w, z in ((.13, 3.88), (.22, 4.36))])
    for a in (-1, 1):
        for b in (-1, 1):
            sweep('iron', [(a * .135, b * .135, 3.86), (a * .225, b * .225, 4.38)], .025, 4, False, caps=(False, False))
    loft('iron', [[(a * w, b * w, z) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))] for w, z in ((.31, 4.34), (.31, 4.4), (.09, 4.62), (.02, 4.82))])
    finish([(-12.6, -7.2, 0, 0), (3.9, -7.2, 0, 0), (12.6, -7.2, 0, 0), (-4.2, 7.2, 0, 0)])


def build():
    MATS.clear()
    TILE.clear()
    for ob in list(bpy.context.scene.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    surfaces()
    ground()
    viaduct()
    railway()
    shaft()
    gallery()
    signal_room()
    roof()
    stair()
    semaphore()
    street()


if __name__ == '__main__':
    build()
