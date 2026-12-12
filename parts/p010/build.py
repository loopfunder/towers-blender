"""
The Verdigris Rain Cistern. Blender kit refinement.
Original public model SHA-256 516a26967460c8f04fa911cc429fda608a06f7237d4df478f8f7f679279497da.
Keep this model with the original slot metadata and creator credit.
Call build() in an empty scene, then use the kit embedded glTF exporter.
"""
import bmesh
import math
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


def weatherfield(u, v, nx, ny):
    # Periodic value noise, smoothly interpolated across both texture seams.
    i,j=floor(nx*u),floor(ny*v)
    x,y=nx*u-i,ny*v-j
    x,y=x*x*(3.-2.*x), y*y*(3.-2.*y)
    a=speck(i%nx,j%ny)*(1-x)+speck((i+1)%nx,j%ny)*x
    b=speck(i%nx,(j+1)%ny)*(1-x)+speck((i+1)%nx,(j+1)%ny)*x
    return a*(1-y)+b*y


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
    joints = kind in ('block', 'brick', 'faience', 'english', 'flagstone')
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
            colour_bias=(0.,0.,0.)
            if joints:
                courses = 12 if kind in ('brick','english') else 8
                y = v * courses
                # Alternate rows of stretchers and headers in English brickwork.
                across = courses if kind == 'english' and floor(y)%2 else courses//2
                x = u * across + .5 * (floor(y) % 2)
                bed = min(abs(x-round(x)) * n / across, abs(y-round(y)) * n / courses)
                recess = clamp(1.-bed*.64)
                face = speck(floor(x) % across, floor(y))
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
            elif kind in ('marble','tuff'):
                field=weatherfield(u,v,6,5)+.5*weatherfield(u,v,17,21)
                if kind == 'marble':
                    vein=.19*exp(-19*abs(sin(a+1.49*sin(b)+2.3*field)))
                    delta=.079*field+.097*grit-vein
                    chisel=.022*field+.011*grit
                    colour_bias=(.025*field,.011*field,0.)
                else:
                    delta=.249*field+.153*grit
                    chisel=.057*field+.124*grit
            elif kind == 'water':
                wave=sin(6.*b+1.37*sin(3*a-.34*b)+.357*stain)
                delta=.097*wave+.066*stain+.013*grit
                chisel=.061*wave+.093*stain
                weather=.042*stain
            elif kind == 'canvas':
                seam=max(0.,1.-abs(2.*u-round(2.*u))*n/4)
                grain=weatherfield(u,v,7,9)
                delta=.115*grain+.077*grit-.147*seam
                chisel=.053*grit+.097*seam
            elif kind == 'render':
                # Rain tracks start at the slab edges and leach into older cement.
                broad=weatherfield(u,v,5,7)+.38*weatherfield(u,v,11,16)
                tracks=weatherfield(u+.003*stain,v,39,5)+.5*weatherfield(u,v,77,8)
                damp=clamp(.064+.826*tracks-.773*broad+.258*grit)
                scale=clamp(1.32*broad+.7*tracks+.73*grit-.17)
                delta=.33*broad+.137*grit-.55*damp+.043*tracks-.131*scale
                chisel=.132*grit+.117*broad-.51*scale
                colour_bias=(.022*scale,.034*damp,-.042*scale)
                weather=-.07*damp
            elif kind == 'lapis':
                line = 11*sin(a+.63*sin(2*b)) + 3.43*sin(5*b+a) + 1.7*stain
                delta = .21*stain + .083*grit + .37*exp(-9*abs(sin(line)))
                chisel = .021*stain + .016*grit
                weather = .17*stain
            elif kind == 'verdigris':
                warp=.066*weatherfield(u,v,6,4)+.01*stain
                oxide=weatherfield(u+warp,v,5,5)+.57*weatherfield(u,v,13,11)
                rain=weatherfield(u+.12*warp,v,43,5)+.28*weatherfield(u,v,18,4)
                bloom=.11*clamp((oxide-.213)*4.)
                delta = .23*oxide+.13*rain+.068*grit
                chisel=.053*oxide+.041*rain+.029*grit
                weather=.112*oxide+.121*rain
                colour_bias=(bloom,.32*bloom,.15*bloom)
            elif kind == 'rolled':
                grain=weatherfield(u,v,5,6)+.317*weatherfield(u,v,11,14)
                streaks=weatherfield(u,v,33,6)
                delta=.16*grain+.101*streaks+.063*grit
                chisel=.035*grain+.015*grit
                weather=.079*grain+.084*streaks
                colour_bias=(.042*grain,.023*streaks,.036*streaks)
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
            colour.extend([clamp(c*(1+delta)+t) for c,t in zip(rgb,colour_bias)] + [1.])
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
    if kind == 'flagstone':
        bs.inputs['Roughness'].default_value=rough
        bs.inputs['Metallic'].default_value=metal
    else:
        channels = nt.nodes.new('ShaderNodeSeparateColor')
        nt.links.new(image('surface', orm), channels.inputs[0])
        nt.links.new(channels.outputs[1], bs.inputs['Roughness'])
        nt.links.new(channels.outputs[2], bs.inputs['Metallic'])
    if kind not in ('glass','satin'):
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
    for x, y, z, angle, *scale in positions:
        obj = bpy.data.objects.new(_title, mesh)
        obj.location = (x,y,z)
        obj.rotation_euler[2] = angle
        if scale:
            obj.scale = scale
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


def ring(key,x,y,z,r,t,n=32,m=6):
    rings = []
    for i in range(n+1):
        a = tau*i/n
        rings.append([(x+(r+t*cos(-tau*k/m))*cos(a), y+(r+t*cos(-tau*k/m))*sin(a),
                       z+t*sin(-tau*k/m)) for k in range(m)])
    loft(key,rings,True,True,False)


def array(positions):
    """Batch repeating motifs into one draw per finish, preserving mapped metres."""
    source = (_points[:], _faces[:], _surfaces[:], _uv[:], _smooth[:])
    group(_title)
    pts, faces, keys, uv, normals = source
    for x,y,z,angle in positions:
        ca,sa = cos(angle),sin(angle)
        offset = len(_points)
        _points.extend((x+ca*u-sa*v, y+sa*u+ca*v, z+h) for u,v,h in pts)
        _faces.extend(tuple(i+offset for i in face) for face in faces)
        _surfaces.extend(keys)
        _uv.extend(uv)
        _smooth.extend(normals)

# The published slot had no source file. Preserve one measured 45° sector
# of its custom cut stonework, keystones and drilled gussets to six decimals.
# Each pair below consists of (x,y,z) metres followed by face indices.
# The turned catchment, drain, basin and newer metalwork are parametric.

ARCADE_POINTS = [
    (5.480078,5.480078,14.95), (5.480078,5.480078,15.3), (5.621499,5.621499,14.62),
    (5.798275,5.798275,0.72), (5.798275,5.798275,14.25), (5.990831,4.916548,14.95),
    (5.990831,4.916548,15.3), (6.145433,5.043427,14.62), (6.338686,5.202025,0.72),
    (6.338686,5.202025,14.25), (6.44389,4.305669,14.95), (6.44389,4.305669,15.3),
    (6.44943,5.052704,0.72), (6.44943,5.052704,9.0), (6.469955,5.025029,9.382026),
    (6.530907,4.942845,9.752444), (6.610183,4.416783,14.62), (6.630433,4.808649,10.1),
    (6.76551,4.626519,10.414133), (6.818051,4.555676,10.49969), (6.818051,4.555676,14.25),
    (6.83489,3.653325,14.95), (6.83489,3.653325,15.3), (6.914517,4.394732,10.685298),
    (6.929646,6.929646,1.36), (6.929646,6.929646,13.85), (7.011274,3.747604,14.62),
    (7.014499,7.014499,13.95), (7.056926,7.056926,1.18), (7.056926,7.056926,14.2),
    (7.07778,4.122344,10.905256), (7.160067,2.965797,14.95), (7.160067,2.965797,15.3),
    (7.177134,7.177134,0.72), (7.177134,7.177134,1.02), (7.231754,3.865453,11.043404),
    (7.231754,3.865453,14.25), (7.253713,3.819026,11.067324), (7.269058,7.269058,14.5),
    (7.344842,3.042333,14.62), (7.389266,7.389266,14.85), (7.389266,7.389266,15.3),
    (7.412278,3.483768,11.166577), (7.416287,2.249706,14.95), (7.416287,2.249706,15.3),
    (7.575502,6.217054,1.36), (7.575502,6.217054,13.85), (7.575812,3.138004,11.2),
    (7.575812,3.138004,14.25), (7.601086,1.51195,14.95), (7.601086,1.51195,15.3),
    (7.607676,2.307763,14.62), (7.668264,6.293181,13.95), (7.704669,2.777876,11.166577),
    (7.712682,0.759633,14.95), (7.712682,0.759633,15.3), (7.714644,6.331245,1.18),
    (7.714644,6.331245,14.2), (7.75,0.0,14.95), (7.75,0.0,15.3),
    (7.797243,1.550968,14.62), (7.829609,2.42869,11.067324), (7.846056,6.439092,0.72),
    (7.846056,6.439092,1.02), (7.846911,2.380334,11.043405), (7.846911,2.380334,14.25),
    (7.911718,0.779236,14.62), (7.911879,6.037307,0.72), (7.911879,6.037307,1.196699),
    (7.919684,2.089808,10.905256), (7.927764,6.043887,1.18), (7.946548,6.521563,14.5),
    (7.95,0.0,14.62), (7.97147,5.683154,1.36), (7.97147,5.683154,9.0),
    (7.991995,5.655478,9.382026), (7.996847,1.781756,10.685298), (8.042439,1.599741,10.49969),
    (8.042439,1.599741,14.25), (8.045817,5.713949,0.72), (8.045817,5.713949,1.281845),
    (8.052947,5.573295,9.752444), (8.055381,1.512494,10.414133), (8.077959,6.62941,14.85),
    (8.077959,6.62941,15.3), (8.088653,1.288195,10.1), (8.08948,6.110872,0.72),
    (8.08948,6.110872,1.02), (8.113168,1.122929,9.752444), (8.128181,1.021716,9.382026),
    (8.133237,0.987634,0.72), (8.133237,0.987634,9.0), (8.148402,5.444588,10.085782),
    (8.148402,5.444588,13.85), (8.151848,5.438839,10.1), (8.160515,0.803741,0.72),
    (8.160515,0.803741,14.25), (8.177498,5.396044,10.736619), (8.177498,5.396045,10.170483),
    (8.2,0.0,0.72), (8.2,0.0,14.25), (8.242785,5.238426,10.414133),
    (8.248178,5.511257,13.95), (8.260462,5.195753,10.953413), (8.290173,5.208059,10.953413),
    (8.298067,5.544591,14.2), (8.346556,4.987902,10.685298), (8.399799,4.85936,11.208364),
    (8.466769,4.697681,10.905256), (8.479409,4.892336,11.208364), (8.547507,5.711262,14.5),
    (8.553964,4.487177,11.396216), (8.599773,4.376582,11.067324), (8.642828,4.619688,11.354986),
    (8.642828,4.619688,13.85), (8.680676,4.539663,11.396216), (8.688857,5.805709,14.85),
    (8.688857,5.805709,15.3), (8.718267,4.09051,11.51126), (8.741527,4.03436,11.166577),
    (8.748659,4.676256,13.95), (8.801574,4.704539,14.2), (8.864469,4.151069,11.51126),
    (8.887721,3.681414,11.2), (8.887721,3.681414,11.55), (9.033916,3.328468,11.166577),
    (9.054019,3.750297,11.55), (9.054019,3.750298,13.85), (9.057175,3.272317,11.51126),
    (9.066151,4.845958,14.5), (9.164885,3.79622,13.95), (9.17567,2.986246,11.067324),
    (9.203375,3.332876,11.51126), (9.216077,4.926096,14.85), (9.216077,4.926096,15.3),
    (9.220318,3.819181,14.2), (9.221478,2.875651,11.396216), (9.308673,2.665146,10.905256),
    (9.348193,2.928138,11.396216), (9.375643,2.503468,11.208364), (9.378016,2.84479,11.354987),
    (9.378016,2.84479,13.85), (9.428886,2.374926,10.685298), (9.455253,2.536443,11.208364),
    (9.492848,2.879624,13.95), (9.497481,3.933986,14.5), (9.51498,2.167075,10.953413),
    (9.532657,2.124402,10.414133), (9.544691,2.179382,10.953413), (9.550264,2.897041,14.2),
    (9.597944,1.966782,10.736618), (9.597944,1.966784,10.170485), (9.610067,1.918385,10.1),
    (9.611695,1.911885,10.085786), (9.611695,1.911885,13.85), (9.635208,1.753378,9.752444),
    (9.650221,1.652166,9.382026), (9.654541,3.999042,14.85), (9.654541,3.999042,15.3),
    (9.655277,1.618083,1.36), (9.655277,1.618083,9.0), (9.72939,1.935296,13.95),
    (9.729625,1.648879,0.72), (9.729625,1.648879,1.281844), (9.75281,0.960568,1.36),
    (9.75281,0.960568,13.85), (9.788238,1.947001,14.2), (9.8,0.0,1.36),
    (9.8,0.0,13.85), (9.837347,2.984127,14.5), (9.863564,1.325521,0.72),
    (9.863564,1.325521,1.196699), (9.872232,0.97233,13.95), (9.879449,1.332101,1.18),
    (9.92,0.0,13.95), (9.931944,0.978211,1.18), (9.931944,0.978211,14.2),
    (9.98,0.0,1.18), (9.98,0.0,14.2), (10.000027,3.033475,14.85),
    (10.000027,3.033475,15.3), (10.041165,1.399086,0.72), (10.041165,1.399086,1.02),
    (10.082473,2.005528,14.5), (10.101125,0.994874,0.72), (10.101125,0.994874,1.02),
    (10.15,0.0,0.72), (10.15,0.0,1.02), (10.230499,1.007616,14.5),
    (10.249207,2.038694,14.85), (10.249207,2.038694,15.3), (10.28,0.0,14.5),
    (10.39968,1.024279,14.85), (10.39968,1.024279,15.3), (10.45,0.0,14.85),
    (10.45,0.0,15.3),
]

ARCADE_FACES = [
    (186,184,185), (186,185,187), (185,184,181), (185,181,182), (86,62,63), (86,63,87),
    (62,33,34), (62,34,63), (187,185,175), (187,175,177), (173,175,185), (173,185,182),
    (63,56,70), (63,70,87), (63,34,28), (63,28,56), (177,175,164), (177,164,167),
    (163,159,164), (164,175,173), (171,163,164), (164,173,171), (68,70,56), (56,45,73),
    (73,80,68), (68,56,73), (56,28,24), (56,24,45), (167,164,165), (167,165,168),
    (155,153,154), (154,165,164), (164,159,160), (156,155,154), (154,164,160), (154,160,156),
    (143,140,141), (154,153,152), (152,151,150), (148,143,141), (154,152,150), (150,148,141),
    (141,154,150), (132,126,127), (127,141,140), (138,132,127), (127,140,138), (115,113,114),
    (114,127,126), (122,115,114), (114,126,122), (94,92,93), (93,114,113), (93,113,109),
    (98,94,93), (97,98,93), (93,109,104), (93,104,97), (73,45,46), (46,93,92),
    (46,92,81), (74,73,46), (46,81,75), (46,75,74), (45,24,25), (45,25,46),
    (168,165,172), (168,172,174), (165,154,161), (165,161,172), (154,141,144), (154,144,161),
    (141,127,130), (141,130,144), (127,114,120), (127,120,130), (114,93,102), (114,102,120),
    (93,46,52), (93,52,102), (46,25,27), (46,27,52), (174,172,176), (174,176,178),
    (172,161,166), (172,166,176), (161,144,149), (161,149,166), (144,130,135), (144,135,149),
    (130,120,121), (130,121,135), (120,102,105), (120,105,121), (102,52,57), (102,57,105),
    (52,27,29), (52,29,57), (178,176,188), (178,188,191), (176,166,183), (176,183,188),
    (166,149,169), (166,169,183), (149,135,145), (149,145,169), (135,121,129), (135,129,145),
    (121,105,110), (121,110,129), (105,57,71), (105,71,110), (57,29,38), (57,38,71),
    (191,188,192), (191,192,194), (188,183,189), (188,189,192), (183,169,179), (183,179,189),
    (169,145,157), (169,157,179), (145,129,133), (145,133,157), (129,110,116), (129,116,133),
    (110,71,83), (110,83,116), (71,38,40), (71,40,83), (194,192,193), (194,193,195),
    (192,189,190), (192,190,193), (189,179,180), (189,180,190), (179,157,158), (179,158,180),
    (157,133,134), (157,134,158), (133,116,117), (133,117,134), (116,83,84), (116,84,117),
    (83,40,41), (83,41,84), (195,193,55), (195,55,59), (193,190,50), (193,50,55),
    (190,180,44), (190,44,50), (180,158,32), (180,32,44), (158,134,22), (158,22,32),
    (134,117,11), (134,11,22), (117,84,6), (117,6,11), (84,41,1), (84,1,6),
    (59,55,54), (59,54,58), (55,50,49), (55,49,54), (50,44,43), (50,43,49),
    (44,32,31), (44,31,43), (32,22,21), (32,21,31), (22,11,10), (22,10,21),
    (11,6,5), (11,5,10), (6,1,0), (6,0,5), (58,54,66), (58,66,72),
    (54,49,60), (54,60,66), (49,43,51), (49,51,60), (43,31,39), (43,39,51),
    (31,21,26), (31,26,39), (21,10,16), (21,16,26), (10,5,7), (10,7,16),
    (5,0,2), (5,2,7), (72,66,96), (72,96,100), (66,60,78), (66,78,96),
    (60,51,65), (60,65,78), (51,39,48), (51,48,65), (39,26,36), (39,36,48),
    (26,16,20), (26,20,36), (16,7,9), (16,9,20), (7,2,4), (7,4,9),
    (100,96,95), (100,95,99), (91,90,95), (96,78,77), (96,77,82), (91,95,96),
    (89,91,96), (96,82,85), (88,89,96), (96,85,88), (77,78,65), (65,64,69),
    (76,77,65), (65,69,76), (64,65,48), (48,47,53), (61,64,48), (48,53,61),
    (42,47,48), (48,36,35), (37,42,48), (48,35,37), (30,35,36), (36,20,19),
    (23,30,36), (36,19,23), (18,19,20), (9,8,12), (9,12,13), (18,20,9),
    (17,18,9), (9,13,14), (15,17,9), (9,14,15), (9,4,3), (9,3,8),
    (99,95,184), (99,184,186), (184,95,90), (90,162,170), (170,181,184), (184,90,170),
    (67,79,12), (12,8,62), (62,86,67), (12,62,67), (8,3,33), (8,33,62),
    (73,74,13), (13,12,79), (79,80,73), (73,13,79), (74,75,14), (74,14,13),
    (14,75,81), (14,81,15), (17,15,81), (81,92,94), (81,94,17), (101,18,17),
    (17,94,98), (17,98,101), (101,106,23), (19,18,101), (23,19,101), (108,30,23),
    (108,23,106), (108,112,37), (35,30,108), (37,35,108), (119,42,37), (119,37,112),
    (47,42,119), (47,119,123), (125,53,47), (125,47,123), (53,125,131), (53,131,61),
    (64,61,131), (131,137,69), (64,131,69), (69,137,142), (69,142,76), (77,76,142),
    (142,147,82), (77,142,82), (147,151,152), (152,85,82), (152,82,147), (88,85,152),
    (152,153,155), (152,155,88), (88,155,156), (88,156,89), (89,156,160), (89,160,91),
    (90,91,160), (159,163,162), (90,160,159), (159,162,90), (163,171,170), (163,170,162),
    (67,68,80), (67,80,79), (98,97,103), (103,107,111), (111,118,124), (124,128,136),
    (136,139,146), (146,150,151), (146,151,147), (124,136,146), (103,111,124), (101,98,103),
    (106,101,103), (146,147,142), (146,142,137), (108,106,103), (112,108,103), (124,146,137),
    (124,137,131), (112,103,124), (119,112,124), (124,131,125), (123,119,124), (124,125,123),
    (67,86,87), (70,68,67), (87,70,67), (104,103,97), (107,103,104), (107,104,109),
    (113,115,111), (111,107,109), (111,109,113), (122,118,111), (122,111,115), (126,124,118),
    (126,118,122), (132,128,124), (132,124,126), (136,128,132), (136,132,138), (140,143,139),
    (139,136,138), (139,138,140), (146,139,143), (146,143,148), (150,146,148), (182,181,170),
    (170,171,173), (170,173,182),
]

IMPOST_POINTS = [
    (7.632632,6.397892,9.05), (7.655593,6.342459,8.72), (7.946433,5.640311,8.72),
    (7.969394,5.584878,9.05), (8.048378,6.570099,9.05), (8.071339,6.514667,8.72),
    (8.362178,5.812518,8.72), (8.385139,5.757085,9.05), (8.616129,4.023521,12.3),
    (8.677358,3.875701,11.22), (8.876353,3.395283,11.22), (8.937582,3.247463,12.3),
    (9.059591,4.207209,12.3), (9.12082,4.059389,11.22), (9.319816,3.578971,11.22),
    (9.381044,3.43115,12.3), (9.584317,1.686106,9.05), (9.607279,1.630673,8.72),
    (9.898118,0.928525,8.72), (9.921079,0.873092,9.05), (10.000063,1.858314,9.05),
    (10.023025,1.802881,8.72), (10.313864,1.100732,8.72), (10.336824,1.0453,9.05),
]

IMPOST_FACES = [
    (10,11,8), (10,8,9), (15,14,13), (15,13,12), (10,9,13), (10,13,14),
    (9,8,12), (9,12,13), (8,11,15), (8,15,12), (11,10,14), (11,14,15),
    (18,19,16), (18,16,17), (23,22,21), (23,21,20), (18,17,21), (18,21,22),
    (17,16,20), (17,20,21), (16,19,23), (16,23,20), (19,18,22), (19,22,23),
    (2,3,0), (2,0,1), (7,6,5), (7,5,4), (2,1,5), (2,5,6),
    (1,0,4), (1,4,5), (0,3,7), (0,7,4), (3,2,6), (3,6,7),
]

GUSSET_POINTS = [
    (7.9,-0.17,15.25), (7.9,-0.17,22.775692), (7.9,0.17,15.25),
    (7.9,0.17,22.775692), (8.33,-0.17,18.0), (8.33,0.17,18.0),
    (8.401302,-0.17,17.687603), (8.401302,-0.17,18.312397), (8.401302,0.17,17.687603),
    (8.401302,0.17,18.312397), (8.601088,-0.17,17.43708), (8.601088,-0.17,18.56292),
    (8.601088,0.17,17.43708), (8.601088,0.17,18.56292), (8.616667,-0.17,23.707941),
    (8.616667,0.17,23.707941), (8.889785,-0.17,17.298052), (8.889785,-0.17,18.701948),
    (8.889785,0.17,17.298052), (8.889785,0.17,18.701948), (9.13,-0.17,21.4),
    (9.13,0.17,21.4), (9.1914,-0.17,21.130993), (9.1914,-0.17,21.669008),
    (9.1914,0.17,21.130993), (9.1914,0.17,21.669008), (9.210215,-0.17,17.298052),
    (9.210215,-0.17,18.701948), (9.210215,0.17,17.298052), (9.210215,0.17,18.701948),
    (9.333333,-0.17,24.64019), (9.333333,0.17,24.64019), (9.363437,-0.17,20.915264),
    (9.363437,-0.17,21.884735), (9.363437,0.17,20.915264), (9.363437,0.17,21.884735),
    (9.445475,0.17,21.924242), (9.498913,-0.17,17.43708), (9.498913,-0.17,18.56292),
    (9.498913,0.17,17.43708), (9.498913,0.17,18.56292), (9.529999,-0.17,21.964949),
    (9.612037,-0.17,20.795546), (9.612037,-0.17,22.004456), (9.612037,0.17,20.795546),
    (9.612037,0.17,22.004456), (9.687786,-0.17,18.32608), (9.687786,0.17,18.32608),
    (9.698698,-0.17,17.687603), (9.698698,-0.17,18.312397), (9.698698,0.17,17.687603),
    (9.698698,0.17,18.312397), (9.703093,-0.17,20.795546), (9.729117,0.17,20.795546),
    (9.77,-0.17,18.0), (9.77,0.17,18.0), (9.887963,-0.17,20.795546),
    (9.887963,-0.17,22.004456), (9.887963,0.17,20.795546), (9.887963,0.17,22.004456),
    (10.05,-0.17,25.572439), (10.05,0.17,25.572439), (10.136563,-0.17,20.915264),
    (10.136563,-0.17,21.884735), (10.136563,0.17,20.915264), (10.136563,0.17,21.884735),
    (10.3,-0.17,15.25), (10.3,0.17,15.25), (10.3086,-0.17,21.130993),
    (10.3086,-0.17,21.669008), (10.3086,0.17,21.130993), (10.3086,0.17,21.669008),
    (10.37,-0.17,21.4), (10.37,0.17,21.4), (10.766666,-0.17,26.504688),
    (10.766666,0.17,26.504688), (11.483334,-0.17,27.436937), (11.483334,0.17,27.436937),
    (12.2,-0.17,28.369186), (12.2,0.17,28.369186),
]

GUSSET_FACES = [
    (26,16,0), (66,78,76), (76,74,60), (60,30,14), (14,41,43), (14,43,57),
    (60,14,57), (60,57,63), (26,0,66), (37,26,66), (76,60,63), (76,63,69),
    (48,37,66), (54,48,66), (76,69,72), (66,76,72), (54,66,72), (54,72,68),
    (52,46,49), (49,54,68), (49,68,62), (56,52,49), (62,56,49), (41,14,1),
    (0,16,10), (0,10,6), (33,41,1), (23,33,1), (0,6,4), (1,0,4),
    (20,23,1), (22,20,1), (1,4,7), (1,7,11), (22,1,11), (22,11,17),
    (32,22,17), (32,17,27), (46,52,42), (42,32,27), (38,46,42), (27,38,42),
    (12,18,2), (2,3,15), (15,36,35), (15,35,25), (8,12,2), (5,8,2),
    (15,25,21), (5,2,15), (9,5,15), (9,15,21), (13,9,21), (13,21,24),
    (19,13,24), (19,24,34), (29,19,34), (44,53,47), (29,34,44), (44,47,40),
    (44,40,29), (45,36,15), (15,31,61), (61,75,77), (77,79,67), (67,2,18),
    (67,18,28), (45,15,61), (59,45,61), (67,28,39), (67,39,50), (59,61,77),
    (65,59,77), (67,50,55), (51,47,53), (77,67,55), (55,51,53), (55,53,58),
    (71,65,77), (73,71,77), (55,58,64), (55,64,70), (73,77,55), (55,70,73),
    (0,2,67), (0,67,66), (66,67,79), (66,79,78), (78,79,77), (78,77,76),
    (76,77,75), (76,75,74), (74,75,61), (74,61,60), (60,61,31), (60,31,30),
    (30,31,15), (30,15,14), (14,15,3), (14,3,1), (1,3,2), (1,2,0),
    (49,51,55), (49,55,54), (46,38,40), (40,47,51), (51,49,46), (46,40,51),
    (38,27,29), (38,29,40), (27,17,19), (27,19,29), (17,11,13), (17,13,19),
    (11,7,9), (11,9,13), (7,4,5), (7,5,9), (4,6,8), (4,8,5),
    (6,10,12), (6,12,8), (12,10,16), (12,16,18), (18,16,26), (18,26,28),
    (28,26,37), (28,37,39), (39,37,48), (39,48,50), (54,55,50), (54,50,48),
    (69,71,73), (69,73,72), (63,65,71), (63,71,69), (63,57,59), (63,59,65),
    (57,43,45), (57,45,59), (45,43,41), (41,33,35), (36,45,41), (41,35,36),
    (33,23,25), (33,25,35), (23,20,21), (23,21,25), (20,22,24), (20,24,21),
    (22,32,34), (22,34,24), (34,32,42), (34,42,44), (53,44,42), (52,56,58),
    (53,42,52), (52,58,53), (58,56,62), (58,62,64), (68,70,64), (68,64,62),
    (72,73,70), (72,70,68),
]

def build():
    prepare()
    finish('basalt','Tooled Basalt','434850',.748,.04,'tuff',4.474,119)
    finish('stone','Weathered Limestone','d3bd94',.741,.02,'block',3.629,146)
    finish('bronze','Riveted Patinated Bronze','8f5230',.357,.639,'rolled',8.279,157,.191)
    finish('verdigris','Rain-Washed Verdigris Copper','33847a',.397,.421,'verdigris',6.241,169,.199)
    finish('steel','Brushed Dark Steel','38464d',.348,.626,'bronze',3.831,92)
    finish('water','Basin Water','176079',.149,.294,'water',2.372,117,.472)
    finish('brass','Wrought brass straps','dba450',.273,.742,'bronze',2.463,95)
    finish('foam','Clear spillage','81cbdb',.143,.212,'water',1.976,84,.528)

    group('Measured arcade with carved arch reveals')
    # Follow the curve of each ashlar course continuously through the bays.
    uvs=[]
    for face in ARCADE_FACES:
        pts=[Vector(ARCADE_POINTS[i]) for i in face]
        a,b,c=pts
        centre=(a+b+c)/3
        normal=(b-a).cross(c-a).normalized()
        if abs(normal.z)>.78:
            uvs.append([(p.x,p.y) for p in pts])
        elif abs(centre.x*normal.x+centre.y*normal.y)>5.17:
            uvs.append([(9.25*atan2(p.y,p.x),p.z) for p in pts])
        else:
            uvs.append([(hypot(p.x,p.y),p.z) for p in pts])
    add('stone',ARCADE_POINTS,ARCADE_FACES,uv=uvs)
    add('stone',IMPOST_POINTS,IMPOST_FACES)
    add('bronze',GUSSET_POINTS,GUSSET_FACES)
    array([(0,0,0,j*pi/4) for j in range(8)])
    place()

    group('Stepped plinth and listening basin')
    turn('basalt',0,0,[(13.90,0.),(13.90,.22),(13.86,.25),(13.30,.25),(13.30,.47),
        (13.26,.5),(12.7,.5),(12.7,.72),(12.66,.75)],40,smooth=False)
    turn('basalt',0,0,[(5.7,.72),(5.7,1.22),(5.62,1.36),(5.45,1.44),(5.2,1.44),
        (5.06,1.38),(5.,1.26),(5.,1.)],32,smooth=False)
    drum('water',0,0,1.076,5.015,.124,32)
    turn('bronze',0,0,[(1.1,.95),(1.1,1.32),(.86,1.48),(.56,1.7),(.42,2.),(.42,2.35),
        (1.3,2.72),(1.42,2.86),(1.3,2.93),(.52,2.74),(.4,3.),(.36,6.),(.44,6.06),
        (.44,6.3),(.36,6.36),(.36,12.55),(.55,12.78),(.76,13.2),(1.,13.72)],16)
    place()

    group('Hammered catchment and verdigris lining')
    profile=[(.9,13.60),(5.156,19.136),(5.265,19.179),(5.486,19.467),(5.5,19.584),
        (8.6,23.616),(8.709,23.659),(8.93,23.947),(8.944,24.064),(13.2,29.6),
        (13.46,29.72),(13.6,29.95),(13.56,30.17),(13.38,30.26),(13.16,30.14),(13.,29.98)]
    # The turned shell remains open at the rim. Continue down the inner wall.
    section=[[(r*cos(j*tau/48),r*sin(j*tau/48),z) for j in range(48)] for r,z in
             profile+[(12.8,29.441),(1.12,14.247)]]
    loft('bronze',section[:-2],True,True,False)
    loft('verdigris',section[-3:],True,True,False)
    add('bronze',section[0],[tuple(range(47,-1,-1))])
    add('verdigris',section[-1],[tuple(range(48))])
    turn('bronze',0,0,[(1.02,14.127),(.98,14.547),(.82,14.927),(.5,15.197)],16)
    turn('bronze',0,0,[(.42,14.847),(.36,15.347),(.3,15.847),(.3,30.4),(.42,30.5),
        (.42,30.75),(.3,30.85),(.3,32.2),(1.05,32.55),(1.12,32.68),(.9,32.8),(.42,33.35),
        (.2,33.75),(.06,34.30)],14)
    place()

    group('Rain leaders with steel anchors and ferrules')
    turn('steel',10.717,.843,[(.3,.6),(.29,1.07),(.145,1.419),(.145,26.753)],10)
    for z in (5.,11.,19.,24.):
        drum('brass',10.717,.843,z-.122,.218,.244,8)
        if z<15.:
            block('steel',10.19,.843,z-.082,1.184,.166,.164)
        else:
            block('steel',10.717,.472,z-.082,.166,.928,.164)
    place([(0.,0.,0.,j*pi/2) for j in range(4)])

    group('Driven rivets at the three seams')
    for r,z in ((5.378,19.329),(8.818,23.804),(13.547,29.987)):
        rod('brass',(r-.093,0,z+.043),(r+.117,0,z-.071),.123,5)
    place([(0.,0.,0.,pi/24+j*tau/24) for j in range(24)])

    group('Rain straps and bronze bearing shoes')
    block('steel',9.055,0,15.176,2.581,.737,.378)
    block('brass',9.055,0,15.493,2.474,.623,.096)
    rod('brass',(10.287,0.,15.439),(12.22,0.,28.384),.121,5)
    # Reveal the stepped collars at the spring of each pier.
    block('bronze',9.784,0.,8.866,.225,2.352,.153)
    place([(0.,0.,0.,j*pi/4) for j in range(8)])
    group('Vertical seams of the copper collector')
    rod('brass',(1.398,0.,14.273),(13.29,0.,29.681),.102,5)
    place([(0.,0.,0.,pi/8+j*pi/4) for j in range(8)])
    group('Basin streams and concentric ripples')
    sweep('foam',[(1.312+.973*i/6,0.,2.902+.271*i/6-2.036*(i/6)**2) for i in range(7)],.062,5)
    ring('foam',2.26,0.,1.192,.235,.038,9,4)
    place([(0.,0.,0.,j*pi/2) for j in range(4)])


if __name__ == "__main__":
    build()
