"""
The Night Atlas Theatre. A self-contained Blender study in metres.
Run build() in a new Blender scene, then use tools/blender/export_part.py.
"""
import bpy
from math import atan2, cos, sin, pi, tau, sqrt, floor, hypot, radians, ceil, exp
from mathutils import Vector, Matrix


# Dimensions in metres. Floors rise on +Z, the visitor approaches from -Y.
# Each swatch has a scale in metres so neighbouring courses meet at the same height.
_MATS, _TILES = {}, {}


def clamp(v):
    return min(1., max(0., v))


def speck(x, y):
    k = (x * 982451653 + y * 104729 + 73309) & 0xffffffff
    k = ((k ^ (k >> 16)) * 2246822519) & 0xffffffff
    return ((k ^ (k >> 13)) & 65535) / 65535. - .5


def wall_occlusion(heights, n):
    """Bake shadow into the recessed joints of an actual displaced masonry sample."""
    # Surround the tile with a few extra courses to prevent a seam at either edge.
    pad = 5
    pitch = n + 2 * pad + 1
    coords = [(i / n, j / n, heights[j % n][i % n] / n)
              for j in range(-pad, n + pad + 1) for i in range(-pad, n + pad + 1)]
    faces = [(k, k + 1, k + 1 + pitch, k + pitch) for k in range(pitch * (pitch - 1))
             if k % pitch != pitch - 1]
    mesh = bpy.data.meshes.new('Masonry relief sample')
    mesh.from_pydata(coords, [], faces)
    mesh.update()
    uv = mesh.uv_layers.new(name='Baking')
    uv.data.foreach_set('uv', [a for loop in mesh.loops for a in coords[loop.vertex_index][:2]])
    obj = bpy.data.objects.new('Mortar bed', mesh)
    ctx = bpy.context
    ctx.collection.objects.link(obj)
    ctx.view_layer.objects.active = obj
    obj.select_set(True)
    img = bpy.data.images.new('Baked joints', width=n, height=n, alpha=False, float_buffer=True)
    img.colorspace_settings.name = 'Non-Color'
    mat = bpy.data.materials.new('Baking card')
    if not mat.node_tree:
        mat.use_nodes = True
    target = mat.node_tree.nodes.new('ShaderNodeTexImage')
    target.image = img
    mat.node_tree.nodes.active = target
    mesh.materials.append(mat)
    scene = ctx.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 12
    scene.cycles.seed = 17
    scene.cycles.use_denoising = False
    bpy.ops.object.bake(type='AO', margin=0)
    pixels = list(img.pixels)[::4]
    bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.meshes.remove(mesh)
    bpy.data.materials.remove(mat)
    bpy.data.images.remove(img)
    return pixels


def finish(key, name, hexcolour, rough, metal, kind, metres, n=96, glaze=0., glow=None):
    """Build a periodic material swatch and pack the three PBR maps in memory."""
    rgb = tuple(int(hexcolour[k:k+2], 16) / 255 for k in (0, 2, 4))
    joints = kind in ('block', 'brick', 'faience')
    colour, orm, normal, heights = [], [], [], []
    for j in range(n):
        row = []
        v = j / n
        for i in range(n):
            u = i / n
            grit = speck(i, j)
            a, b = u*tau, v*tau
            stain = (.36 * sin(3*a + 2*b + .9*sin(a - 2*b)) +
                     .31 * cos(5*a - 4*b + 1.7*sin(b)) + .18 * sin(11*a + 3*b) +
                     .15 * sin(13*b - 9*a + 2.*sin(3*b)))
            streak = .55*cos(9*a+sin(2*b)) + .45*sin(25*a+1.5*sin(b))
            chisel = .1*stain + .04*grit
            delta = .12*stain + .11*grit + .04*streak
            weather = 0.
            if joints:
                courses = 8 if kind != 'brick' else 12
                y = v * courses
                x = u * (courses // 2) + .5 * (floor(y) % 2)
                bed = min(abs(x-round(x)) * n / (courses//2), abs(y-round(y)) * n / courses)
                recess = clamp(1.-bed*.64)
                face = speck(floor(x) % (courses//2), floor(y))
                chisel += .18*face - .91*recess
                delta += .22*face - .26*recess
                weather = .11*recess
            elif kind == 'timber':
                vein = sin(23*a + 4*sin(4*a + .5*sin(2*b)) + .7*stain)
                chisel = .06*vein + .035*stain
                delta += .17*vein + .12*streak
            elif kind == 'sheet':
                seam = max(0., 1.-abs(4*u-round(4*u))*n/5)
                chisel = .015*stain + .42*seam
                delta += .08*streak-.18*seam
                weather = .06*stain
            elif kind == 'bronze':
                chisel *= .35
                delta = .12*stain + .04*grit + .05*sin(32*b + .1*streak)
                weather = .14*max(0., -stain)
            elif kind == 'glass':
                delta = .06*stain-.033*streak+.02*grit
                chisel = .002*sin(4*a+3*b)
            elif kind == 'slate':
                lip = max(0.,1.-abs(6*v-round(6*v))*n/8)
                delta += .11*streak - .27*lip
                chisel += .045*sin(12*a) - .55*lip
            row.append(chisel)
            colour.extend([clamp(c*(1+delta)) for c in rgb] + [1.])
            orm.extend((1., clamp(rough + weather - delta*.24), metal, 1.))
        heights.append(row)
    if joints:
        occlusion = wall_occlusion(heights, n)
        for i, ao in enumerate(occlusion):
            for k in range(3):
                colour[4*i+k] *= .5 + .5*clamp(ao)
    for j in range(n):
        for i in range(n):
            dx = .5*(heights[j][i-1] - heights[j][(i+1)%n])
            dy = .5*(heights[j-1][i] - heights[(j+1)%n][i])
            fac = .5 / sqrt(1. + dx*dx + dy*dy)
            normal.extend((.5 + fac*dx, .5 + fac*dy, .5 + fac, 1.))

    mat = bpy.data.materials.new(name)
    if not mat.node_tree:
        mat.use_nodes = True
    mat.use_backface_culling = True
    nt = mat.node_tree
    bs = nt.nodes.get('Principled BSDF')

    def image(label, values, data=True):
        img = bpy.data.images.new(name+' '+label, width=n, height=n, alpha=False)
        if data:
            img.colorspace_settings.name = 'Non-Color'
        img.pixels.foreach_set(values)
        img.update()
        img.pack()
        node = nt.nodes.new('ShaderNodeTexImage')
        node.image = img
        node.label = label
        return node.outputs['Color']

    nt.links.new(image('albedo', colour, False), bs.inputs['Base Color'])
    channels = nt.nodes.new('ShaderNodeSeparateColor')
    nt.links.new(image('surface', orm), channels.inputs[0])
    nt.links.new(channels.outputs[1], bs.inputs['Roughness'])
    nt.links.new(channels.outputs[2], bs.inputs['Metallic'])
    bump = nt.nodes.new('ShaderNodeNormalMap')
    nt.links.new(image('relief', normal), bump.inputs['Color'])
    nt.links.new(bump.outputs['Normal'], bs.inputs['Normal'])
    if glaze:
        bs.inputs['Coat Weight'].default_value = glaze
        bs.inputs['Coat Roughness'].default_value = .13
    if glow:
        bs.inputs['Emission Color'].default_value = (*glow[:3], 1.)
        bs.inputs['Emission Strength'].default_value = glow[3]
    _MATS[key] = mat
    _TILES[key] = metres


def prepare():
    _MATS.clear()
    _TILES.clear()
    for obj in list(bpy.context.scene.objects):
        bpy.data.objects.remove(obj, do_unlink=True)


def group(name):
    global _title, _points, _faces, _surfaces, _uv, _smooth
    _title = name
    _points, _faces, _surfaces, _uv, _smooth = [], [], [], [], []


def place(positions=((0.,0.,0.,0.),)):
    """Reuse a mesh for each matching bay, including all its joinery and glass."""
    mesh = bpy.data.meshes.new(_title)
    mesh.from_pydata(_points, [], _faces)
    mesh.update()
    for key in dict.fromkeys(_surfaces):
        mesh.materials.append(_MATS[key])
    keys = list(dict.fromkeys(_surfaces))
    mesh.polygons.foreach_set('material_index', [keys.index(k) for k in _surfaces])
    mesh.polygons.foreach_set('use_smooth', _smooth)
    uv = mesh.uv_layers.new(name='Surface')
    uv.data.foreach_set('uv', _uv)
    mesh.update()
    count = 0
    for x, y, z, angle in positions:
        obj = bpy.data.objects.new(_title, mesh)
        obj.location = (x,y,z)
        obj.rotation_euler[2] = angle
        bpy.context.collection.objects.link(obj)
        count += 1
    print(_title, len(mesh.loop_triangles)*count, 'triangles')


def add(key, pts, faces, smooth=0, uv=None):
    offset = len(_points)
    _points.extend(pts)
    tile = _TILES[key]
    for k, face in enumerate(faces):
        _faces.append(tuple(i+offset for i in face))
        _surfaces.append(key)
        _smooth.append(k < smooth)
        if uv and k < len(uv):
            coords = uv[k]
        else:
            # Project vertical faces on their own horizontal tangent, keeping
            # all mortar beds level. Use planar mapping on paving and soffits.
            a, b, c = [Vector(pts[i]) for i in face[:3]]
            normal = (b-a).cross(c-a).normalized()
            if abs(normal.z) > .8:
                coords = [(pts[i][0], pts[i][1]) for i in face]
            else:
                axis = Vector((-normal.y, normal.x, 0)).normalized()
                up = normal.cross(axis)
                coords = [(axis.dot(Vector(pts[i])), up.dot(Vector(pts[i]))) for i in face]
        _uv.extend(a/tile for pair in coords for a in pair)


def loft(key, rings, rounded=False, unwrap=False, close=True):
    """Solid from CCW sections. Continuous arc-length UVs for turned surfaces."""
    n = len(rings[0])
    pts = [p for ring in rings for p in ring]
    faces, uv = [], []
    if unwrap:
        u = [0.]
        ref = max(rings, key=lambda r: (Vector(r[0])-Vector(r[1])).length)
        for i in range(n):
            u.append(u[-1] + (Vector(ref[i]) - Vector(ref[(i+1)%n])).length)
        v = [rings[0][0][2]]
    for k in range(len(rings)-1):
        if unwrap:
            v.append(v[-1]+(Vector(rings[k+1][0])-Vector(rings[k][0])).length)
        for i in range(n):
            a = k*n+i
            b = k*n+(i+1)%n
            faces.append((a,b,b+n,a+n))
            if unwrap:
                uv.append(((u[i],v[k]),(u[i+1],v[k]),(u[i+1],v[k+1]),(u[i],v[k+1])))
    smooth = len(faces) if rounded else 0
    if close:
        faces.extend([tuple(reversed(range(n))), tuple(range(len(pts)-n,len(pts)))])
    add(key, pts, faces, smooth, uv)


def prism(key, xy, z0, z1):
    loft(key, [[(x,y,z) for x,y in xy] for z in (z0,z1)])


def rect(x, y, z, w, d, cut=0., angle=0.):
    a, b = w*.5, d*.5
    c = min(cut,a*.99,b*.99)
    poly = [(-a,-b),(a,-b),(a,b),(-a,b)] if c <= 0 else [
        (-a+c,-b),(a-c,-b),(a,-b+c),(a,b-c),(a-c,b),(-a+c,b),(-a,b-c),(-a,-b+c)]
    ca,sa = cos(angle),sin(angle)
    return [(x+i*ca-j*sa, y+i*sa+j*ca, z) for i,j in poly]


def block(key, x,y,z, w,d,h, cut=0., angle=0., bevel=0.):
    b = min(bevel, min(w,d,h)*.49)
    if b:
        rings = [rect(x,y,z+t,w-2*q,d-2*q, max(cut,b)-.55*q,angle)
                 for t,q in ((0,b),(b,0),(h-b,0),(h,b))]
    else:
        rings = [rect(x,y,z+t,w,d,cut,angle) for t in (0,h)]
    loft(key, rings)


def turn(key,x,y,profile,n=24,phase=0.,smooth=True):
    loft(key,[[(x+r*cos(phase+tau*i/n), y+r*sin(phase+tau*i/n),z)
               for i in range(n)] for r,z in profile],smooth,True)


def drum(key,x,y,z,r,h,n=24,phase=0.,smooth=True):
    turn(key,x,y,[(r,z),(r,z+h)],n,phase,smooth)


def sheet(key, xz, y, depth):
    """Extrude a CCW elevation toward the rear."""
    rings = [[(x, y+t, z) for x,z in reversed(xz)] for t in (0,depth)]
    loft(key, rings)


def sweep(key, path, r, n=6, smooth=True, axis=None):
    """Parallel-transport a circular section along a centreline."""
    pts = [Vector(p) for p in path]
    rings = []
    for i,p in enumerate(pts):
        tangent = (pts[min(len(pts)-1,i+1)]-pts[max(0,i-1)]).normalized()
        if not i:
            ref = Vector(axis) if axis else Vector((1,0,0) if abs(tangent.x)<.8 else (0,1,0))
        ref = (ref - tangent*ref.dot(tangent)).normalized()
        side = tangent.cross(ref)
        rings.append([tuple(p+r*(cos(tau*k/n)*ref+sin(tau*k/n)*side)) for k in range(n)])
    loft(key, rings, smooth, True)


def rod(key, start, end, r, n=6):
    sweep(key,[start,end],r,n,n>4)


def arch(key,x,y,z,rx,rz,t,d,n=20,start=0.,end=pi):
    # Rectangular archivolt section with a continuously modelled intrados.
    rings = []
    for j in range(n+1):
        a = start+(end-start)*j/n
        rings.append([(x+(rx+s)*cos(a), y+b, z+(rz+s)*sin(a))
                      for s,b in ((0,0),(t,0),(t,d),(0,d))])
    loft(key,rings)


def dome(key,x,y,z,r,h,n=32,steps=9,cap=.95):
    profile = [(r*cos(.5*pi*cap*i/steps), z+h*sin(.5*pi*cap*i/steps))
               for i in range(steps+1)]
    turn(key,x,y,profile,n)


def ring(key,x,y,z,r,t,n=32,m=6):
    rings = []
    for i in range(n+1):
        a = tau*i/n
        rings.append([(x+(r+t*cos(-tau*k/m))*cos(a), y+(r+t*cos(-tau*k/m))*sin(a),
                       z+t*sin(-tau*k/m)) for k in range(m)])
    loft(key,rings,True,True,False)


def setbacks(x, y, sections):
    """Stacked cornice profiles share joints and never hide floors inside a wall."""
    rings = [rect(x,y,z,w,d,c) for mat,z,w,d,c in sections]
    for a,b,section in zip(rings,rings[1:],sections):
        loft(section[0],[a,b],close=False)
    add(sections[0][0],rings[0],[tuple(reversed(range(len(rings[0]))))])
    add(sections[-1][0],rings[-1],[tuple(range(len(rings[-1])))])


# Honey glass bulbs trace the bronze canopy and a double-sided ATLAS sign hangs over three sunburst doors. Fluted terracotta piers frame the balconies below a copper dome and brass armillary sphere.


def finishes():
    finish('clay', 'Fired russet architectural tile', 'a45337', .71, .01, 'block', 3.2, 160)
    finish('stone', 'Honed champagne limestone', 'c6a784', .73, .0, 'stone', 3.2, 112)
    finish('base', 'Polished veined black granite', '343436', .39, .03, 'stone', 2.4, 96, .17)
    finish('brass', 'Chased brass inlay', 'c68d46', .24, .83, 'bronze', 1.2, 96)
    finish('iron', 'Blued steel framework', '273437', .32, .71, 'bronze', 1.8, 80)
    finish('glass', 'Porter green mirror glass', '264046', .108, .41, 'glass', 2.4, 80, .58)
    finish('copper', 'Standing seam weathered copper', '42746b', .40, .49, 'sheet', 2.4, 144)
    finish('lamp', 'Honey opal theatre lamps', 'd29446', .2, .11, 'glass', 1., 64, .3, (1.,.50,.12,2.5))


def street():
    group('01 • Bullnose plinth and limestone approach')
    levels = [('base',0,27.48,28.40,.92),('base',.155,27.48,28.40,.92)]
    for j in range(5):
        w,d,z = 26.92-.55*j,27.58-.77*j,.195+.155*j
        levels.extend([('base',z-.04,w,d,.92),('stone',z+.1,w,d,.92),
                       ('stone',z+.115,w-.04,d-.04,.92)])
    levels.extend([('base',.93,24.1,23.56,1.2),('base',1.06,24.1,23.56,1.2),
                   ('stone',1.085,23.98,23.42,1.2)])
    setbacks(0,0,levels)
    block('clay',0,.7,1.04,23.9,22.5,17.45,1.6)
    for z,h,material,d in [(6.72,.4,'base',.34),
                           (7.04,.27,'stone',.58),(16.8,.36,'base',.26),
                           (17.25,.19,'brass',.5),(17.58,.41,'stone',.8),
                           (18.08,.63,'base',.35),(18.61,.16,'brass',.55)]:
        # An open L-shaped belt turns inward at the façade.
        w=23.9+d
        loft(material,[rect(0,.7,z+dz,w-sm,w-1.4-sm,1.6) for dz,sm in
                       ((.018,d+.14),(.012,.1),(.045,0),(h-.04,0),(h,.1),(h-.012,d+.14))],close=False)
    # Splayed apron that carries the vertical fly tower into the auditorium.
    loft('copper',[rect(0,.7,18.34,24.1,22.67,1.65),rect(0,.7,20.8,17.15,17.15,2.86)])
    place()

    group('02 • Glazed archivolts with cast sunburst transoms')
    # Front surface at y=0. Two leaves, fanlight and paired pull handles.
    xz = [(-1.35,0.),(1.35,0.)]+[(1.35*cos(pi*j/18),3.21+1.35*sin(pi*j/18)) for j in range(19)]
    sheet('glass',xz,-.16,.23)
    for s in (-1,1):
        block('stone',s*1.52,-.13,0,.36,.5,3.26,.04)
        block('brass',s*1.32,-.19,.02,.087,.125,3.22)
        block('base',s*1.52,-.14,0,.46,.58,.49,.058)
        block('brass',s*1.52,-.17,3.1,.51,.56,.18,.04)
        block('brass',s*.68,-.183,.02,1.27,.11,.35)
        block('brass',s*.68,-.19,2.67,1.26,.108,.089)
        block('brass',s*.188,-.297,1.12,.082,.093,.68,.025)
        for h in (1.19,1.72):
            block('brass',s*.188,-.221,h,.076,.16,.065)
        block('brass',s*.68,-.183,.22,1.27,.105,.23)
    block('brass',0,-.194,.05,.106,.115,3.24)
    block('brass',0,-.21,3.21,2.76,.14,.11)
    arch('stone',0,-.38,3.21,1.34,1.34,.36,.53,22)
    arch('brass',0,-.396,3.21,1.34,1.34,.077,.31,22)
    arch('brass',0,-.255,3.23,.48,.48,.066,.15,14)
    for j in range(1,8):
        a = pi*j/8
        rod('brass',(0,-.207,3.23),(1.37*cos(a),-.207,3.23+1.37*sin(a)),.036,5)
    block('lamp',0,-.343,4.48,.23,.35,.41,.048)
    place([(x,-10.54,.82,0) for x in (-3.58,0,3.58)])

    group('03 • Street piers and box office windows')
    for s in (-1,1):
        for x in (5.82,9.79):
            block('base',s*x,-10.64,.88,.83,.83,5.98,.12)
            for dx in (-.21,0,.21):
                block('brass',s*x+dx,-11.,1.42,.082,.17,4.75,.03)
            block('stone',s*x,-10.64,1.17,1.,.96,.32,.12)
        block('iron',s*7.79,-10.6,1.24,2.9,.46,5.47,.16)
        block('glass',s*7.79,-10.86,1.97,2.35,.23,3.25,.07)
        block('brass',s*7.79,-10.89,1.81,2.7,.6,.23,.1)
        for dx in [-1.15,0,1.15]:
            block('brass',s*7.79+dx,-11.,2.01,.079,.13,3.25)
        for z in [3.9,5.15]:
            block('brass',s*7.79,-11.,z,2.41,.13,.1)
        for u in (-.57,.57):
            # Brass speech grilles and half-round ticket hatches.
            arch('brass',s*7.79+u,-11.049,2.03,.22,.16,.049,.1,10)
            for k in range(5):
                dz = .073*(k-2)
                block('brass',s*7.79+u,-10.99,2.68+dz,.46-abs(dz),.081,.043)
        block('lamp',s*7.79,-10.863,5.48,2.27,.15,.37)
    place()

    group('03a • Illuminated shell sconces on the chamfers')
    for s in (-1,1):
        a=pi/4*s
        def on(dx,dy):
            return (s*11.15+dx*cos(a)-dy*sin(a),-9.75+dx*sin(a)+dy*cos(a))
        block('iron',*on(0,-.01),2.82,1.4,.28,10.87,.137,a)
        for j in range(-2,3):
            dz=abs(j)*.47
            block('brass',*on(.25*j,-.146),3.24+dz,.233,.25,10.03-2*dz,.062,a)
            block('lamp',*on(.25*j,-.26),5.08+dz,.118,.127,6.78-2*dz,.04,a)
        for z in (5.91,10.9):
            block('brass',*on(0,-.26),z,1.46,.31,.106,.04,a)
    place()

    group('04 • Streamlined bronze canopy and opal chasers')
    for z,w,d,h,mat in [(5.76,7.06,3.23,.19,'brass'),(5.94,6.94,3.09,.31,'iron'),
                        (6.23,7.15,3.24,.13,'lamp'),(6.35,7.26,3.35,.13,'brass'),
                        (6.47,7.16,3.26,.39,'iron'),(6.84,7.3,3.39,.18,'brass')]:
        arc=[(w*cos(tau*i/48),-10.37+d*sin(tau*i/48)) for i in range(48)]
        prism(mat,arc,z,z+h)
    for j in range(43):
        a=pi+j*pi/42
        drum('lamp',7.14*cos(a),-10.37+3.25*sin(a),6.53,.094,.205,7)
    for s in (-1,1):
        for dep in (11.4,12.1):
            rod('brass',(s*5.61,-dep,6.91),(s*5.61,-10.38,8.12),.052,6)
    place()


def galleries():
    # Outer side and rear elevations repeat the foyer's vertical window rhythm.
    group('05 • Side walls, inset windows and ribbed pilasters')
    for i in range(5):
        x=3.71*(i-2)
        block('iron',x,-.05,1.43,3.06,.19,15.42)
        block('glass',x,-.16,1.78,2.76,.18,14.79)
        for u in (-.92,0,.92):
            block('brass',x+u,-.25,1.74,.082,.13,14.9)
        for z in (4.36,7.44,10.52,13.6,16.4):
            block('iron',x,-.26,z,2.88,.19,.16)
    for i in range(6):
        x=3.71*(i-2.5)
        block('stone',x,-.24,1.37,.65,.71,15.43,.13)
        for dx in (-.145,.145):
            block('clay',x+dx,-.64,1.77,.157,.51,15.02,.043,.62 if dx>0 else -.62)
        block('brass',x,-.33,5.98,.79,.78,.19,.12)
        block('base',x,-.33,1.06,.81,.78,1.51,.12)
    place([(11.94,.7,0,pi/2),(-11.94,.7,0,-pi/2),(0,11.94,0,pi)])

    group('06 • Screen wall behind the promenade')
    block('iron',0,-10.46,7.21,20.12,.65,9.65)
    block('glass',0,-10.8,7.41,19.82,.17,9.23)
    for i in range(-8,9):
        block('brass',i*1.19,-10.92,7.39,.096,.18,9.32)
    for s in (-1,1):
        for x in (5.88,9.8):
            block('stone',s*x,-10.89,7.18,.73,.95,9.64,.17)
            block('brass',s*x,-11.36,7.21,.16,.11,9.49)
    place()

    group('07 • Bowed cantilever balconies with returned nosings')
    def point(a,r,z):
        return (r*cos(a),-10.63+.348*r*sin(a),z)
    for dz,r,h,mat in ((0,6.12,.28,'stone'),(.23,6.31,.16,'brass'),(.38,6.06,.51,'iron'),
                       (.88,6.11,.1,'brass')):
        pts=[point(pi+pi*i/26,r,0)[:2] for i in range(27)]
        prism(mat,pts,dz,dz+h)
    for j in range(19):
        a=pi+pi*j/18
        rod('brass',point(a,6.046,.86),point(a,6.046,1.47),.041,5)
    for i in range(1,8):
        a=pi+i*pi/8
        # Hammered stars, each one normal to the balcony's bowed face.
        c=Vector(point(a,6.077,.63))
        t=atan2(-.348*cos(a),sin(a))
        tangent=Vector((cos(t),sin(t),0))
        for j in range(4):
            u=j*pi/4
            v=(.18 if not j%2 else .121)*(tangent*cos(u)+Vector((0,0,sin(u))))
            rod('brass',c-v,c+v,.025,5)
    sweep('brass',[point(pi+pi*i/30,6.046,1.43) for i in range(31)],.067,6)
    place([(0,0,z,0) for z in (7.23,10.44,13.65)])


def fly_tower():
    group('07a • Hand-folded copper standing seams')
    for i in range(-4,5):
        rod('brass',(i*2.09,-10.65,18.45),(i*1.37,-7.72,20.67),.054,5)
        rod('brass',(i*2.09,12.05,18.45),(i*1.37,9.12,20.67),.054,5)
        for s in (-1,1):
            rod('brass',(s*11.96,i*2.09+.7,18.39),(s*8.67,i*1.37+.7,20.72),.054,5)
    place()

    group('08 • Stepped fly tower with splayed corner piers')
    block('clay',0,.58,18.54,17.45,17.45,21.85,3.04,bevel=.081)
    for z,h,w,mat in [(18.71,.42,18.7,'iron'),(19.15,.24,18.35,'brass'),
                      (39.19,.56,17.77,'stone'),(39.78,.28,18.21,'base'),
                      (40.18,.56,18.5,'stone'),(40.68,.16,18.72,'brass'),
                      (40.81,1.12,17.22,'base'),(41.86,.29,17.55,'brass')]:
        loft(mat,[rect(0,.58,z+dz,size,size,3.) for dz,size in
                  ((.006,16.88),(.01,w-.11),(.063,w),(h-.053,w),(h,w-.11),(h-.008,16.88))],close=False)
    loft('copper',[rect(0,.58,40.35,17.21,17.21,3.),rect(0,.58,42.09,16.95,16.95,3.07)])
    place()

    group('09 • Six-storey fluted terracotta bays')
    for i in range(-2,3):
        x=2.21*i
        block('iron',x,-8.76,19.42,1.97,.26,19.74)
        block('glass',x,-8.87,19.71,1.73,.19,19.12)
        for u in (-.55,.55):
            block('brass',x+u,-9.02,19.57,.076,.15,19.42)
        for z in (20.82, 38.56):
            block('lamp',x,-8.963,z,1.05,.107,.139)
        for j in range(1,6):
            z=19.55+j*3.24
            block('iron',x,-9.0,z-.35,1.86,.18,.63)
            block('brass',x,-9.06,z+.2,1.89,.21,.082)
    for j in range(6):
        x=2.21*(j-2.5)
        block('clay',x,-8.78,18.97,.47,.79,20.47,.077)
        for dx in (-.14,0,.14):
            drum('clay',x+dx,-9.16,19.72,.082,18.75,7)
        block('brass',x,-8.84,38.35,.56,.91,.23,.067)
        block('stone',x,-8.82,38.56,.65,.89,.91,.088)
        block('stone',x,-8.87,19.27,.58,.88,.61,.073)
    # Deep diagonal fins occupy the chamfered corners.
    for i in range(-2,3):
        a=pi/4
        x,y=7.18+i*.49,-7.18+i*.49
        block('clay',x,y,18.93,.61,1.14,21.31,.12,a)
        block('stone',x+.37,y-.37,19.8,.35,.34,19.28,.075,a)
        block('brass',x+.51,y-.51,20.03,.109,.11,18.66,.021,a)
    place([(0,.58,0,i*pi/2) for i in range(4)])


def neon():
    # Physical strokes in both faces of the blade. The letters read downwards.
    group('10 • Cast steel blade and bridge brackets')
    for z in (16.23,22.25,29.33,36.07):
        block('iron',0,-10.23,z,.64,4.32,.43,.05)
        for s in (-1,1):
            rod('brass',(s*.24,-8.24,z-1.01),(s*.24,-11.45,z+.16),.087,7)
    block('brass',0,-11.79,14.66,.73,4.53,22.36,.19,bevel=.084)
    block('iron',0,-11.79,14.94,.86,4.12,21.72,.105,bevel=.069)
    block('lamp',0,-14.035,15.64,.23,.115,20.57,.021)
    place([(0,-.21,1.46,0)])

    group('11 • ATLAS, double-sided letterpress')
    glyphs = {
        'A': [[(-.96,0.),(0,2.64),(.96,0.)],[(-.6,1.),(.6,1.)]],
        'T': [[(-.97,2.64),(.97,2.64)],[(0,2.64),(0.,0.)]],
        'L': [[(-.82,2.64),(-.82,0.),(.93,0.)]],
        'S': [[(.89,2.32),(.55,2.64),(-.57,2.64),(-.88,2.31),(-.88,1.73),
               (-.55,1.41),(.58,1.21),(.9,.88),(.9,.29),(.57,0.),(-.55,0.),(-.88,.32)]]}
    for i,ch in enumerate('ATLAS'):
        for path in glyphs[ch]:
            for a,b in zip(path,path[1:]):
                p=(a[0],-.456,32.93-i*3.89+a[1])
                q=(b[0],-.456,32.93-i*3.89+b[1])
                rod('lamp',p,q,.139,8)
        if i<4:
            block('brass',0,-.45,32.25-i*3.89,1.41,.11,.061)
    for x in (-1.76,1.76):
        block('brass',x,-.442,15.47,.104,.12,20.43)
    place([(0,-12.,1.46,pi/2),(0,-12.,1.46,-pi/2)])


def rotunda():
    group('12 • Starlight lounge, cornice and copper cap')
    y=.58
    turn('stone',0,y,[(8.08,42.04),(8.08,42.41),(7.49,42.9),(7.49,43.35)],48)
    drum('brass',0,y,43.22,7.76,.35,48)
    drum('glass',0,y,43.47,6.5,6.35,64)
    for z in (43.92,46.97,49.58):
        drum('brass',0,y,z,6.59,.14,64)
    drum('lamp',0,y,48.94,6.55,.26,64)
    turn('clay',0,y,[(6.97,49.65),(7.51,50.18),(7.57,50.81),(7.38,51.13)],48)
    drum('brass',0,y,50.51,7.73,.21,48)
    dome('copper',0,y,50.97,7.27,6.32,64,14)
    turn('brass',0,y,[(1.42,57.05),(1.41,57.28),(1.14,57.53),(.74,57.7),
                      (.77,58.08),(.5,58.36),(.34,58.95)],32)
    place()
    group('13 • Paired mullions, scallops and standing ribs')
    # Four linked quarter drums keep the entire ribbed dome portable.
    for i in range(5):
        a=tau*i/20
        x,y=6.87*cos(a),6.87*sin(a)
        drum('clay',x,y,43.45,.37,6.44,12)
        for z in (43.48,49.36):
            drum('stone',x,y,z,.53,.45,12)
        for delta in (-.078,.078):
            t=a+delta
            drum('brass',6.48*cos(t),6.48*sin(t),43.42,.061,6.32,6)
        arc=[]
        for k in range(11):
            t=1.42*k/10
            r=7.28*cos(t)
            arc.append((r*cos(a),r*sin(a),50.97+6.33*sin(t)))
        sweep('brass',arc,.092,6)
    place([(0,.58,0,j*pi/2) for j in range(4)])

    group('14 • Armillary finial and eight-point pole star')
    centre=Vector((0,.58,61.46))
    for phi,t in [(0,.108),(pi/2,.093),(pi/4,.055)]:
        u=Vector((cos(phi),sin(phi),0))
        v=Vector((0,0,1))
        arc = [centre+2.62*(u*cos(tau*i/48)+v*sin(tau*i/48)) for i in range(49)]
        sweep('brass',arc,t,6)
    for k in (-1,1):
        v=Vector((0,.866,k*.5))
        u=Vector((1,0,0))
        arc = [centre+2.6*(u*cos(tau*i/48)+v*sin(tau*i/48)) for i in range(49)]
        sweep('brass',arc,.05,5)
    drum('brass',0,.58,58.32,.105,6.6,12)
    turn('lamp',0,.58,[(.053,60.91),(.42,61.11),(.56,61.46),(.42,61.81),(.053,62.01)],20)
    for i in range(8):
        a=tau*i/8
        rod('brass',centre,centre+Vector((1.69*cos(a),0,1.69*sin(a))),.067,7)
    place()


def build():
    prepare()
    finishes()
    street()
    galleries()
    fly_tower()
    neon()
    rotunda()


if __name__ == "__main__":
    build()
