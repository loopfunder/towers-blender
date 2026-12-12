"""
Cedar Terrace Tower. Blender kit refinement.
Original public model SHA-256 c08dd7185a6c09d599a669381ae0fb084de9d68dec3dac03ca58b671d5d17904.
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
    loft(key,rings,close=abs(end-start)<tau-.0001)


def ring(key,x,y,z,r,t,n=32,m=6):
    rings = []
    for i in range(n+1):
        a = tau*i/n
        rings.append([(x+(r+t*cos(-tau*k/m))*cos(a), y+(r+t*cos(-tau*k/m))*sin(a),
                       z+t*sin(-tau*k/m)) for k in range(m)])
    loft(key,rings,True,True,False)

def map_courses(bm,material):
    # Project in metres. A steep wall shares the same course level with its
    # neighbour. The cap and plinth get a separate planar projection.
    uv=bm.loops.layers.uv.verify()
    bm.normal_update()
    m=next(_TILES[key] for key,value in _MATS.items() if value==material)
    for face in bm.faces:
        nx,ny,nz=face.normal
        for loop in face.loops:
            x,y,z=loop.vert.co
            if abs(nz)>.774:
                u,v=x,y
            elif abs(nx)>abs(ny):
                u,v=y,z
            else:
                u,v=x,z
            loop[uv].uv=(u/m,v/m)


def _finalize_bm(name, bm, mat, location=(0.0, 0.0, 0.0)):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    map_courses(bm,mat)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = Vector(location)
    obj.data.materials.append(mat)
    bpy.context.collection.objects.link(obj)
    return obj


def _merge_sub(bm, sub, xf=None):
    if xf is not None:
        bmesh.ops.transform(sub, matrix=xf, verts=sub.verts)
    tmp = bpy.data.meshes.new("_tmp")
    sub.to_mesh(tmp)
    sub.free()
    bm.from_mesh(tmp)
    bpy.data.meshes.remove(tmp)


def _add_box(bm, center, size, rot_z=0.0, rot_y=0.0, bevel=0.02):
    sub = bmesh.new()
    bmesh.ops.create_cube(sub, size=1.0)
    bmesh.ops.scale(sub, vec=Vector(size), verts=sub.verts)
    if bevel > 0.0:
        bmesh.ops.bevel(sub, geom=list(sub.edges), offset=bevel, segments=1, affect="EDGES", clamp_overlap=True)
    xf = Matrix.Translation(Vector(center)) @ Matrix.Rotation(rot_z, 4, "Z") @ Matrix.Rotation(rot_y, 4, "Y")
    _merge_sub(bm, sub, xf)


def _add_cyl(bm, center, r1, r2, height, segs=12, rot_z=0.0, bevel=0.0):
    sub = bmesh.new()
    bmesh.ops.create_cone(sub, cap_ends=True, cap_tris=False, segments=segs, radius1=r1, radius2=r2, depth=height)
    if bevel > 0.0:
        bmesh.ops.bevel(sub, geom=list(sub.edges), offset=bevel, segments=1, affect="EDGES", clamp_overlap=True)
    xf = Matrix.Translation(Vector(center)) @ Matrix.Rotation(rot_z, 4, "Z")
    _merge_sub(bm, sub, xf)


def _add_arch(bm, center, rot_z, span, height, depth, thick, segments=8):
    sub = bmesh.new()
    half = span * 0.5
    spring_z = max(0.2, height - (half + thick))
    inner_pts = [(-half, 0.0), (-half, spring_z)]
    outer_pts = [(-(half + thick), 0.0), (-(half + thick), spring_z)]
    for i in range(1, segments):
        ang = math.pi - (math.pi * i / segments)
        inner_pts.append((math.cos(ang) * half, spring_z + math.sin(ang) * half))
        outer_pts.append((math.cos(ang) * (half + thick), spring_z + math.sin(ang) * (half + thick)))
    inner_pts.extend([(half, spring_z), (half, 0.0)])
    outer_pts.extend([(half + thick, spring_z), (half + thick, 0.0)])

    hy = depth * 0.5
    f_in = [sub.verts.new((x, -hy, z)) for (x, z) in inner_pts]
    f_out = [sub.verts.new((x, -hy, z)) for (x, z) in outer_pts]
    b_in = [sub.verts.new((x, hy, z)) for (x, z) in inner_pts]
    b_out = [sub.verts.new((x, hy, z)) for (x, z) in outer_pts]

    n = len(inner_pts)
    for i in range(n - 1):
        sub.faces.new((f_in[i], f_out[i], f_out[i + 1], f_in[i + 1]))
        sub.faces.new((b_in[i + 1], b_out[i + 1], b_out[i], b_in[i]))
        sub.faces.new((f_out[i], b_out[i], b_out[i + 1], f_out[i + 1]))
        sub.faces.new((b_in[i], f_in[i], f_in[i + 1], b_in[i + 1]))
    sub.faces.new((f_in[0], b_in[0], b_out[0], f_out[0]))
    sub.faces.new((f_out[-1], b_out[-1], b_in[-1], f_in[-1]))
    bmesh.ops.recalc_face_normals(sub, faces=sub.faces)
    xf = Matrix.Translation(Vector(center)) @ Matrix.Rotation(rot_z, 4, "Z")
    _merge_sub(bm, sub, xf)


def _add_square_ring(bm, half_w, thick, z0, z1, bevel=0.02):
    h = z1 - z0
    zc = 0.5 * (z0 + z1)
    bar_len = 2.0 * half_w
    off = half_w - 0.5 * thick
    _add_box(bm, (0.0, off, zc), (bar_len, thick, h), bevel=bevel)
    _add_box(bm, (0.0, -off, zc), (bar_len, thick, h), bevel=bevel)
    _add_box(bm, (off, 0.0, zc), (thick, bar_len - 1.96 * thick, h), bevel=bevel)
    _add_box(bm, (-off, 0.0, zc), (thick, bar_len - 1.96 * thick, h), bevel=bevel)


def _make_lathe(name, profile_rz, mat, steps=16):
    bm = bmesh.new()
    rings = []
    for r, z in profile_rz:
        ring = []
        for k in range(steps):
            ang = 2.0 * math.pi * k / steps
            ring.append(bm.verts.new((math.cos(ang) * r, math.sin(ang) * r, z)))
        rings.append((ring, z))
    for i in range(len(rings) - 1):
        r0, _ = rings[i]
        r1, _ = rings[i + 1]
        for k in range(steps):
            kn = (k + 1) % steps
            bm.faces.new((r0[k], r0[kn], r1[kn], r1[k]))
    pb = bm.verts.new((0.0, 0.0, rings[0][1]))
    pt = bm.verts.new((0.0, 0.0, rings[-1][1]))
    for k in range(steps):
        kn = (k + 1) % steps
        bm.faces.new((pb, rings[0][0][kn], rings[0][0][k]))
        bm.faces.new((rings[-1][0][k], rings[-1][0][kn], pt))
    return _finalize_bm(name, bm, mat)


def _build_tier(
    prefix,
    z0,
    z_top,
    hw,
    glass_hw,
    trim_hw,
    planter_hw,
    fol_hw,
    pergola_hw,
    bay_count,
    has_pergola,
    mats,
    z_perg_top=None,
    z_fol_range=None,
):
    m_stone, m_bronze, m_cedar, m_fol, m_glass, m_basalt = mats
    glass_top = z_top - 0.925 if has_pergola else z_top - 0.125
    # 1. GlassCore
    bm_g = bmesh.new()
    _add_box(bm_g, (0.0, 0.0, 0.5 * (z0 + 0.05 + glass_top)), (2.0 * glass_hw, 2.0 * glass_hw, glass_top - (z0 + 0.05)), bevel=0.04)
    _finalize_bm(f"{prefix}_GlassCore", bm_g, m_glass)

    # 2. WarmSandstone (corner cylindrical piers + arched bays + cornice slab)
    bm_s = bmesh.new()
    pier_r = 1.05 if hw > 6.5 else 0.85
    pier_c = hw - pier_r
    pier_h = z_top - z0 - 0.35
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            _add_cyl(bm_s, (sx * pier_c, sy * pier_c, z0 + 0.5 * pier_h), pier_r, pier_r, pier_h, segs=12, bevel=0.04)

    # Cornice slab at top of tier
    corn_z0 = z_top - 1.15
    _add_box(bm_s, (0.0, 0.0, 0.5 * (corn_z0 + z_top)), (2.0 * hw, 2.0 * hw, z_top - corn_z0), bevel=0.05)

    # Arched bays on 4 sides
    arch_wall_r = hw - 0.55
    arch_h = corn_z0 - z0 + 0.25
    bay_span_total = 2.0 * (pier_c - pier_r * 0.4)
    each_bay = bay_span_total / bay_count
    arch_thick = 0.42 if hw > 6.5 else 0.34
    arch_inner = each_bay - 2.0 * arch_thick
    for side_idx, rz in enumerate((0.0, math.pi * 0.5, math.pi, -math.pi * 0.5)):
        dx = math.sin(rz)
        dy = -math.cos(rz)
        tx = math.cos(rz)
        ty = math.sin(rz)
        for b in range(bay_count):
            off = -0.5 * bay_span_total + (b + 0.5) * each_bay
            cx = dx * arch_wall_r + tx * off
            cy = dy * arch_wall_r + ty * off
            _add_arch(bm_s, (cx, cy, z0), rz, span=arch_inner, height=arch_h, depth=0.90, thick=arch_thick, segments=8)
    _finalize_bm(f"{prefix}_WarmSandstone", bm_s, m_stone)

    # 3. DarkBronzeTrim (mullions & transoms inside bays, seated into GlassCore & Sandstone)
    bm_b = bmesh.new()
    trim_r = glass_hw + 0.04
    bz0 = z0
    bz1 = corn_z0 + 0.15
    for rz in (0.0, math.pi * 0.5, math.pi, -math.pi * 0.5):
        dx = math.sin(rz)
        dy = -math.cos(rz)
        tx = math.cos(rz)
        ty = math.sin(rz)
        for b in range(bay_count):
            off = -0.5 * bay_span_total + (b + 0.5) * each_bay
            cx = dx * trim_r + tx * off
            cy = dy * trim_r + ty * off
            _add_box(bm_b, (cx, cy, 0.5 * (bz0 + bz1)), (0.14, 0.24, bz1 - bz0), rot_z=rz, bevel=0.0)
            _add_box(bm_b, (cx, cy, bz0 + 0.55 * (bz1 - bz0)), (each_bay * 0.72, 0.24, 0.18), rot_z=rz, bevel=0.0)
    _finalize_bm(f"{prefix}_DarkBronzeTrim", bm_b, m_bronze)

    if not has_pergola:
        return

    # 4. PlanterBox
    p_z0 = z_top - 0.073
    p_z1 = z_top + 0.435
    bm_p = bmesh.new()
    _add_square_ring(bm_p, planter_hw+.197, 0.64, p_z0, p_z1, bevel=0.02)
    _finalize_bm(f"{prefix}_PlanterBox", bm_p, m_basalt)

    # 6. OiledCedarTimber (pergola posts, sloped rafters, purlin beams - deduplicated corners)
    bm_c = bmesh.new()
    pz0 = z_top - 0.265
    pz1 = z_perg_top
    post_r = pergola_hw - 0.45
    inner_wall_r = hw - 2.65
    rafter_h = pz1 - 0.45
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            _add_box(bm_c, (sx * post_r, sy * post_r, 0.5 * (pz0 + rafter_h + 0.10)), (0.24, 0.24, rafter_h - pz0 + 0.15), bevel=0.0)
    for side in range(4):
        rz = side * math.pi * 0.5
        dx = math.sin(rz)
        dy = -math.cos(rz)
        tx = math.cos(rz)
        ty = math.sin(rz)
        _add_box(bm_c, (dx * post_r, dy * post_r, 0.5 * (pz0 + rafter_h + 0.10)), (0.24, 0.24, rafter_h - pz0 + 0.15), rot_z=rz, bevel=0.0)
        _add_box(bm_c, (dx * post_r, dy * post_r, rafter_h), (2.0 * post_r + 0.24, 0.28, 0.30), rot_z=rz, bevel=0.0)
        n_raf = 5 if bay_count == 2 else 4
        for r_i in range(n_raf):
            t_off = (-0.80 + 1.60 * (r_i / max(1, n_raf - 1))) * (post_r - 0.35)
            rmid = 0.5 * (pergola_hw + inner_wall_r)
            rx = dx * rmid + tx * t_off
            ry = dy * rmid + ty * t_off
            r_span = pergola_hw - inner_wall_r + 0.4
            dz = pz1 - rafter_h
            ang_slope = math.atan2(dz, r_span)
            sub = bmesh.new()
            bmesh.ops.create_cube(sub, size=1.0)
            bmesh.ops.scale(sub, vec=Vector((0.20, math.hypot(r_span, dz), 0.24)), verts=sub.verts)
            xf = (
                Matrix.Translation(Vector((rx, ry, 0.5 * (rafter_h + pz1))))
                @ Matrix.Rotation(rz, 4, "Z")
                @ Matrix.Rotation(ang_slope, 4, "X")
            )
            _merge_sub(bm_c, sub, xf)
    _finalize_bm(f"{prefix}_OiledCedarTimber", bm_c, m_cedar)


def build():
    prepare()
    finishes()

    m_basalt = _MATS['basalt']
    m_bronze = _MATS['bronze']
    m_cedar = _MATS['cedar']
    m_sand = _MATS['sand']
    m_amber = _MATS['amber']
    m_foliage = _MATS['foliage']
    m_glass = _MATS['glass']

    # Plinth & Entry Stairs
    bm_plinth = bmesh.new()
    _add_cyl(bm_plinth, (0.0, 0.0, 0.588), 13.80, 13.80, 1.176, segs=8, rot_z=math.pi / 8.0, bevel=0.06)
    _add_cyl(bm_plinth, (0.0, 0.0, 1.89), 12.05, 12.05, 1.596, segs=8, rot_z=math.pi / 8.0, bevel=0.06)
    _finalize_bm("Plinth_BasaltFoundation", bm_plinth, m_basalt)

    mats = (m_sand, m_bronze, m_cedar, m_foliage, m_glass, m_basalt)
    _build_tier("T1", 2.425, 12.40, 10.75, 9.70, 10.53, 10.36, 10.531, 10.93, 2, True, mats, z_perg_top=15.23, z_fol_range=(11.759, 13.377))
    _build_tier("T2", 11.025, 20.90, 9.20, 8.15, 8.98, 8.81, 8.947, 9.38, 2, True, mats, z_perg_top=23.73, z_fol_range=(20.329, 22.32))
    _build_tier("T3", 19.525, 29.40, 7.65, 6.60, 7.43, 7.26, 7.435, 7.83, 2, True, mats, z_perg_top=32.23, z_fol_range=(28.70, 30.698))
    _build_tier("T4", 28.025, 37.90, 6.20, 5.15, 5.98, 5.81, 5.983, 6.38, 2, True, mats, z_perg_top=40.73, z_fol_range=(37.438, 38.794))
    _build_tier("T5", 36.525, 45.80, 4.85, 3.80, 4.63, 4.60, 4.436, 4.80, 1, False, mats)

    # Top Garden Parapet, Trough & Shrubs
    bm_par = bmesh.new()
    _add_square_ring(bm_par, 4.66, 0.56, 45.56, 46.54, bevel=0.03)
    _finalize_bm("TopGardenParapet", bm_par, m_sand)

    bm_trough = bmesh.new()
    _add_square_ring(bm_trough, 4.375, 0.55, 45.56, 46.28, bevel=0.02)
    _finalize_bm("TopGardenTrough", bm_trough, m_basalt)

    # Crowning Reading Lantern
    bm_lbase = bmesh.new()
    _add_cyl(bm_lbase, (0.0, 0.0, 46.45), 3.75, 3.75, 1.90, segs=8, rot_z=math.pi / 8.0, bevel=0.04)
    _finalize_bm("LanternBaseOct", bm_lbase, m_sand)

    bm_lcore = bmesh.new()
    _add_cyl(bm_lcore, (0.0, 0.0, 49.80), 2.85, 2.85, 5.15, segs=8, rot_z=math.pi / 8.0, bevel=0.02)
    _finalize_bm("ReadingLanternCore", bm_lcore, m_amber)

    bm_lcedar = bmesh.new()
    for k in range(8):
        ang = k * (math.pi / 4.0) + math.pi / 8.0
        _add_box(bm_lcedar, (math.cos(ang) * 3.10, math.sin(ang) * 3.10, 49.82), (0.28, 0.28, 5.34), rot_z=ang, bevel=0.0)
    _add_cyl(bm_lcedar, (0.0, 0.0, 52.32), 4.55, 4.55, 0.36, segs=8, rot_z=math.pi / 8.0, bevel=0.02)
    _finalize_bm("Lanter_OiledCedarTimber", bm_lcedar, m_cedar)

    bm_lbrz = bmesh.new()
    for k in range(8):
        ang = k * (math.pi / 4.0)
        _add_box(bm_lbrz, (math.cos(ang) * 2.64, math.sin(ang) * 2.64, 49.85), (0.22, 0.16, 5.10), rot_z=ang, bevel=0.0)
    _add_cyl(bm_lbrz, (0.0, 0.0, 50.30), 2.95, 2.95, 0.18, segs=8, rot_z=math.pi / 8.0, bevel=0.0)
    _add_cyl(bm_lbrz, (0.0, 0.0, 53.92), 4.68, 0.95, 3.02, segs=8, rot_z=math.pi / 8.0, bevel=0.02)
    _finalize_bm("Lanter_DarkBronzeTrim", bm_lbrz, m_bronze)

    bm_rrib = bmesh.new()
    for k in range(8):
        ang = k * (math.pi / 4.0) + math.pi / 8.0
        r_bot, z_bot = 4.68, 52.35
        r_top, z_top = 0.95, 55.48
        rm = 0.5 * (r_bot + r_top)
        zm = 0.5 * (z_bot + z_top)
        dr = r_top - r_bot
        dz = z_top - z_bot
        tilt = math.atan2(dr, dz)
        sub = bmesh.new()
        bmesh.ops.create_cube(sub, size=1.0)
        bmesh.ops.scale(sub, vec=Vector((0.24, 0.24, math.hypot(dr, dz) + 0.10)), verts=sub.verts)
        xf = Matrix.Rotation(ang, 4, "Z") @ Matrix.Translation(Vector((rm, 0.0, zm))) @ Matrix.Rotation(tilt, 4, "Y")
        _merge_sub(bm_rrib, sub, xf)
    _finalize_bm("RoofRi_OiledCedarTimber", bm_rrib, m_cedar)

    _make_lathe(
        "ReadingLanternFinial",
        [(0.98, 55.25), (0.95, 55.55), (0.45, 55.85), (0.28, 56.25), (0.05, 56.85)],
        m_bronze,
        steps=16,
    )
    details()

def finishes():
    finish('basalt','BasaltFoundation','424550',.748,.038,'tuff',4.721,88)
    finish('bronze','DarkBronzeTrim','8a4c26',.319,.74,'bronze',2.511,80,.135)
    finish('sand','WarmSandstone','dbb687',.746,.033,'block',4.651,128)
    finish('cedar','OiledCedarTimber','914429',.441,.026,'timber',2.237,90,.051)
    finish('amber','ReadingLanternGlass','ffc479',.194,.096,'glass',3.771,72,.325,(1.,.533,.127,1.079))
    finish('glass','SmokedLoggiaGlass','21536a',.211,.373,'glass',4.652,88,.569)
    finish('foliage','BotanicalFoliage','477044',.76,.0,'tuff',1.91,84)
    finish('leaf','SpringGrowth','a4b351',.633,.0,'tuff',2.446,80)


def details():
    faces=[(0,0,0,j*pi/2) for j in range(4)]
    group('Corner abutments beneath the sandstone piers')
    block('basalt',9.52,-9.52,.0,3.963,3.963,.656,.721)
    block('basalt',9.52,-9.52,.594,3.518,3.518,1.932,.573)
    block('sand',9.52,-9.52,2.255,3.817,3.817,.436,.617)
    place(faces)
    group('Arrival steps')
    stair=[(-14.441,.0),(-11.025,.0),(-11.025,2.694)]
    for j in range(13,-1,-1):
        front=-14.441+.244*j
        stair.append((front,2.694*(j+1)/14))
        if j>0:
            stair.append((front,2.694*j/14))
    sheet('basalt',stair,-5.906,11.812)
    place(faces)

    # Each loggia has a pair of carved quadrant brackets, turned plantings
    # and a private handrail. The loose plumes turn away from one another.
    plants=[]
    for level,hw in enumerate((10.75,9.2,7.65,6.2,4.85)):
        z=12.4+8.5*level if level<4 else 45.8
        pr=hw-.27
        y=-hw+1.047
        pier=hw-(1.05 if level<3 else .85)
        c=(pier-(.42 if level<3 else .34))*(.5 if level<4 else 0)
        span=c if level<4 else pier-.34
        floor=2.691 if level==0 else 12.4+(level-1)*8.5
        group('Garden door and leadwork '+str(level+1))
        for x in ((-c,c) if level<4 else (0.,)):
            r=span-(.436 if level<3 else .356)
            spring=z-.895-span
            for side in (-1,1):
                block('bronze',x+side*r*.537,y-.106,floor,.137,.247,spring-floor+r*.834)
                block('cedar',x+side*.789,y-.151,floor,.157,.329,2.876)
                block('bronze',x+side*.175,y-.129,floor+1.013,.078,.284,.715)
            block('cedar',x,y-.156,floor+2.872,1.895,.354,.194)
            block('amber',x,y-.109,floor+3.097,1.584,.157,.479)
            block('bronze',x,y-.124,spring-.061,r*2.018,.237,.135)
            for j in (1,2,3,5,6,7):
                a=pi*j/8
                rod('bronze',(x,y-.118,spring),(x+cos(a)*r,y-.118,spring+sin(a)*r),.064,4)
        if level<4:
            block('cedar',0,-pr,z+1.197,pr*2+.167,.173,.153)
            block('bronze',0,-pr,z+.839,pr*2+.066,.084,.086)
            block('bronze',0,-pr,z-.988,pr*2+.843,.665,.165)
            for side in (-1,1):
                arch('cedar',side*pr,-pr-.099,z+2.373,1.264,1.268,.178,.198,6,
                     pi if side>0 else 1.5*pi,1.5*pi if side>0 else tau)
                arch('cedar',0,-pr-.093,z+2.386,1.057,1.056,.143,.186,5,
                     1.5*pi if side>0 else pi,tau if side>0 else 1.5*pi)
                for i in range(1,6):
                    block('bronze',side*i*pr/6,-pr,z+.351,.077,.091,.874)
        place(faces)
        shrubs=8 if level<2 else (6 if level<4 else 3)
        for side in range(4):
            a=side*pi/2
            for j in range(shrubs):
                off=(2*j+1-shrubs)*(hw-1.15)/shrubs
                d=hw-(.516 if level<4 else .83)
                s=.857+.227*sin(2.37*j+.91*side+.4*level)
                plants.append((off*cos(a)+d*sin(a),off*sin(a)-d*cos(a),z+.378,j*2.13+side,1.,1.,s))
    group('Broadleaf shrubs in terraced beds')
    for k in range(6):
        a=k*2.4
        r=.491 if k else .0
        x,y=r*cos(a),r*sin(a)
        h=1.41 if not k else .784+.231*cos(a*4)
        # A raised fold on either side of each central vein.
        bottom=(x*.279,y*.279,-.097)
        tip=(x+.291*cos(a),y+.291*sin(a),h)
        loop=[(x+.317*cos(t)*sin(a)+.201*sin(t)*cos(a),
               y-.317*cos(t)*cos(a)+.201*sin(t)*sin(a),h*.469) for t in (0,pi/2,pi,3*pi/2)]
        add('foliage' if k<4 else 'leaf',[bottom,tip]+loop,
            [(0,3,2),(0,4,3),(0,5,4),(0,2,5),(1,2,3),(1,3,4),(1,4,5),(1,5,2)])
    place(plants)

    group('Lantern tie and radial tracery')
    for s in (-1,1):
        rod('bronze',(0,-2.747,50.335),(s*1.151,-2.747,52.341),.096,5)
    block('cedar',0,-2.861,48.093,2.542,.233,.157)
    place([(0,0,0,j*pi/4) for j in range(8)])


if __name__ == "__main__":
    build()
