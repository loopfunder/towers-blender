"""
Tradewind Mill Tower. Blender kit refinement.
Original public model SHA-256 8cc2b289cbc890ec6f34b482152b43c9ec5c8021ef3a2675501b0bbce88e8c6e.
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


def _finalize_bm(name, bm, mat):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    map_courses(bm,mat)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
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


def _add_box(bm, center, size, rot_z=0.0, rot_y=0.0, bevel=0.0):
    sub = bmesh.new()
    bmesh.ops.create_cube(sub, size=1.0)
    bmesh.ops.scale(sub, vec=Vector(size), verts=sub.verts)
    if bevel > 0.0:
        bmesh.ops.bevel(sub, geom=list(sub.edges), offset=bevel, segments=1, affect="EDGES", clamp_overlap=True)
    xf = Matrix.Translation(Vector(center)) @ Matrix.Rotation(rot_z, 4, "Z") @ Matrix.Rotation(rot_y, 4, "Y")
    _merge_sub(bm, sub, xf)


def _add_box_xf(bm, xf, size):
    sub = bmesh.new()
    bmesh.ops.create_cube(sub, size=1.0)
    bmesh.ops.scale(sub, vec=Vector(size), verts=sub.verts)
    _merge_sub(bm, sub, xf)


def _add_cyl(bm, center, r1, r2, height, segs=8, rot_z=0.0, bevel=0.0):
    sub = bmesh.new()
    bmesh.ops.create_cone(sub, cap_ends=True, cap_tris=False, segments=segs, radius1=r1, radius2=r2, depth=height)
    if bevel > 0.0:
        bmesh.ops.bevel(sub, geom=list(sub.edges), offset=bevel, segments=1, affect="EDGES", clamp_overlap=True)
    xf = Matrix.Translation(Vector(center)) @ Matrix.Rotation(rot_z, 4, "Z")
    _merge_sub(bm, sub, xf)


def _add_lathe(bm, profile_rz, steps=16):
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


def _add_ring_annulus(bm, r_in, r_out, z0, z1, steps=20):
    ring_bi, ring_bo, ring_ti, ring_to = [], [], [], []
    for k in range(steps):
        ang = 2.0 * math.pi * k / steps
        ca, sa = math.cos(ang), math.sin(ang)
        ring_bi.append(bm.verts.new((ca * r_in, sa * r_in, z0)))
        ring_bo.append(bm.verts.new((ca * r_out, sa * r_out, z0)))
        ring_ti.append(bm.verts.new((ca * r_in, sa * r_in, z1)))
        ring_to.append(bm.verts.new((ca * r_out, sa * r_out, z1)))
    for k in range(steps):
        kn = (k + 1) % steps
        bm.faces.new((ring_bo[k], ring_bo[kn], ring_to[kn], ring_to[k]))
        bm.faces.new((ring_ti[k], ring_ti[kn], ring_bi[kn], ring_bi[k]))
        bm.faces.new((ring_ti[k], ring_to[k], ring_to[kn], ring_ti[kn]))
        bm.faces.new((ring_bi[k], ring_bi[kn], ring_bo[kn], ring_bo[k]))


def _add_arch(bm, center, rot_z, span, height, depth, thick, segments=6):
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


def build():
    prepare()
    finishes()

    m_basalt = _MATS['basalt']
    m_iron = _MATS['iron']
    m_stone = _MATS['stone']
    m_copper = _MATS['copper']
    m_cedar = _MATS['cedar']
    m_glass = _MATS['glass']
    m_amber = _MATS['amber']

    pi8 = math.pi / 8.0

    # 1. BasaltBastionPlinth
    bm_pl = bmesh.new()
    _add_cyl(bm_pl, (0.0, 0.0, 4.0035), 10.65, 7.85, 8.007, segs=8, rot_z=pi8, bevel=0.04)
    _add_cyl(bm_pl, (0.0, 0.0, 0.50), 10.65, 10.65, 1.00, segs=8, rot_z=pi8, bevel=0.04)
    for k in range(8):
        ang = k * (math.pi / 4.0) + pi8
        _add_box(bm_pl, (math.cos(ang) * 9.189, math.sin(ang) * 9.189, 3.92), (1.35, 0.90, 7.30), rot_z=ang, rot_y=-0.34, bevel=0.03)
    # Front-right diagonal entry portal (-45 deg -> +X, -Y_bl)
    d_ang = -math.pi * 0.25
    _add_box(bm_pl, (math.cos(d_ang) * 9.50, math.sin(d_ang) * 9.50, 1.00), (2.20, 4.20, 2.00), rot_z=d_ang, bevel=0.04)
    _add_arch(bm_pl, (math.cos(d_ang) * 9.713, math.sin(d_ang) * 9.713, 1.80), d_ang + math.pi * 0.5, span=2.40, height=4.40, depth=1.60, thick=0.55)
    _finalize_bm("BasaltBastionPlinth", bm_pl, m_basalt)

    # 2. OctagonalLimestoneShaft
    bm_sh = bmesh.new()
    _add_cyl(bm_sh, (0.0, 0.0, 22.43), 8.21, 6.04, 40.84, segs=8, rot_z=pi8, bevel=0.04)
    for z_band, r_band in ((10.5, 7.85), (15.5, 7.60), (20.5, 7.35), (25.5, 7.10), (30.5, 6.85), (35.5, 6.60), (39.3, 6.42), (42.5, 6.26)):
        _add_cyl(bm_sh, (0.0, 0.0, z_band), r_band, r_band, 0.70, segs=8, rot_z=pi8, bevel=0.03)
    # Arched window surrounds around shaft
    bm_sg = bmesh.new()
    bm_amb = bmesh.new()
    for w_z, w_r, is_amb in ((11.0, 7.05, False), (20.5, 6.65, True), (30.5, 6.20, False)):
        for k in range(4):
            ang = k * math.pi * 0.5
            ca, sa = math.cos(ang), math.sin(ang)
            _add_arch(bm_sh, (ca * w_r, sa * w_r, w_z), ang + math.pi * 0.5, span=1.90, height=3.80, depth=1.00, thick=0.42, segments=8)
            target_bm = bm_amb if is_amb else bm_sg
            _add_box(target_bm, (ca * (w_r + 0.15), sa * (w_r + 0.15), w_z + 1.65), (0.45, 1.80, 3.20), rot_z=ang)
    # Entry glowing door
    _add_box(bm_amb, (math.cos(d_ang) * 9.662, math.sin(d_ang) * 9.662, 3.60), (0.90, 2.10, 2.90), rot_z=d_ang)
    _finalize_bm("OctagonalLimestoneShaft", bm_sh, m_stone)

    # 3. PatinatedCopperWindCapAndDome
    bm_cop = bmesh.new()
    _add_lathe(bm_cop, [(6.00, 42.60), (6.72, 43.20), (6.30, 45.00), (5.60, 47.20), (4.65, 49.40), (3.60, 50.00)], steps=16)
    _add_lathe(bm_cop, [(3.55, 53.50), (3.45, 55.20), (2.75, 57.10), (1.45, 58.65), (0.30, 59.29)], steps=24)
    for k in range(8):
        ang = k * (math.pi / 4.0) + pi8
        _add_box(bm_cop, (math.cos(ang) * 5.20, math.sin(ang) * 5.20, 46.20), (0.24, 0.22, 6.80), rot_z=ang, rot_y=-0.38)
    _finalize_bm("PatinatedCopperWindCapAndDome", bm_cop, m_copper)

    # Watchman lantern drum (WarmAmberLantern + SmokedTowerGlazing collar)
    _add_cyl(bm_amb, (0.0, 0.0, 51.56), 3.10, 3.10, 3.525, segs=16)
    _add_cyl(bm_sg, (0.0, 0.0, 53.30), 3.18, 3.18, 0.45, segs=16)
    _finalize_bm("SmokedTowerGlazing", bm_sg, m_glass)
    _finalize_bm("WatchmanCupolaAmberGlow", bm_amb, m_amber)

    # 4. CastIronHubAndCupolaFrame
    bm_ir = bmesh.new()
    # Entry frame
    _add_box(bm_ir, (math.cos(d_ang) * 9.897, math.sin(d_ang) * 9.897, 3.45), (0.50, 2.30, 2.70), rot_z=d_ang)
    # Lower gallery brackets & ring at Z=39.4..41.2
    _add_ring_annulus(bm_ir, 7.25, 7.50, 40.95, 41.18, steps=24)
    _add_ring_annulus(bm_ir, 7.25, 7.50, 40.20, 40.38, steps=24)
    for k in range(16):
        ang = k * (2.0 * math.pi / 16.0)
        ca, sa = math.cos(ang), math.sin(ang)
        _add_box(bm_ir, (ca * 7.36, sa * 7.36, 40.35), (0.12, 0.12, 1.65), rot_z=ang)
        _add_box(bm_ir, (ca * 6.50, sa * 6.50, 39.20), (1.90, 0.16, 0.25), rot_z=ang, rot_y=-0.35)
    # Upper watchman gallery brackets & ring at Z=49.0..50.6
    _add_ring_annulus(bm_ir, 4.35, 4.55, 50.40, 50.60, steps=20)
    for k in range(12):
        ang = k * (2.0 * math.pi / 12.0)
        ca, sa = math.cos(ang), math.sin(ang)
        _add_box(bm_ir, (ca * 4.44, sa * 4.44, 49.85), (0.10, 0.10, 1.50), rot_z=ang)
        _add_box(bm_ir, (ca * 3.85, sa * 3.85, 49.15), (1.30, 0.14, 0.22), rot_z=ang, rot_y=-0.25)
    # Watchman cupola mullions & spire
    for k in range(8):
        ang = k * (math.pi / 4.0)
        _add_box(bm_ir, (math.cos(ang) * 3.22, math.sin(ang) * 3.22, 51.60), (0.14, 0.14, 3.80), rot_z=ang)
    _add_cyl(bm_ir, (0.0, 0.0, 59.15), 0.18, 0.05, 0.69, segs=8)

    # Windshaft axle & hub pointing along d_ang (-45 deg -> +X, -Y_bl)
    hub_r = 8.643
    hx, hy, hz = math.cos(d_ang) * hub_r, math.sin(d_ang) * hub_r, 36.20
    hub_xf = Matrix.Translation(Vector((hx * 0.72, hy * 0.72, hz))) @ Matrix.Rotation(d_ang, 4, "Z")
    _add_box_xf(bm_ir, hub_xf, (6.20, 0.55, 0.55))
    hub_cap_xf = Matrix.Translation(Vector((hx, hy, hz))) @ Matrix.Rotation(d_ang, 4, "Z") @ Matrix.Rotation(math.pi * 0.5, 4, "Y")
    sub_hc = bmesh.new()
    bmesh.ops.create_cone(sub_hc, cap_ends=True, cap_tris=False, segments=12, radius1=0.95, radius2=0.35, depth=1.35)
    _merge_sub(bm_ir, sub_hc, hub_cap_xf)
    _finalize_bm("CastIronHubAndCupolaFrame", bm_ir, m_iron)

    # 5. SculptedTimberSailsAndGallery & 6. WeatheredCanvasSailcloth
    bm_tim = bmesh.new()
    # Gallery deck ring at Z=39.4..39.75
    _add_ring_annulus(bm_tim, 5.45, 7.45, 39.40, 39.75, steps=24)

    # Spiral exterior timber stair from Z=2.075 up to Z=39.6
    n_steps = 193
    for s in range(n_steps):
        t = s / (n_steps - 1)
        ang = -0.587 + t * (2.65 * math.pi)
        sz = 2.15 + t * 37.35
        r_shaft = 7.45 - t * 1.95 + 1.293 * max(0., 1.-t/.158)
        r_mid = r_shaft + 0.85
        ca, sa = math.cos(ang), math.sin(ang)
        _add_box(bm_tim, (ca * r_mid, sa * r_mid, sz), (2.30, 0.396, 0.204), rot_z=ang, bevel=0.0)
        # Outer handrail post
        if s % 3 == 0:
            _add_box(bm_tim, (ca * (r_mid + 0.90), sa * (r_mid + 0.90), sz + 0.55), (0.14, 0.14, 1.25), rot_z=ang)
        if s % 3 == 0 and s < n_steps - 1:
            t_next = (s + 3) / (n_steps - 1)
            ang2 = -0.587 + t_next * (2.65 * math.pi)
            r2 = (7.45 - t_next * 1.95 + 1.293 * max(0., 1.-t_next/.158)) + 1.75
            z2 = 2.15 + t_next * 37.35 + 1.10
            p1 = Vector((ca * (r_mid + 0.90), sa * (r_mid + 0.90), sz + 1.10))
            p2 = Vector((math.cos(ang2) * r2, math.sin(ang2) * r2, z2))
            mid = 0.5 * (p1 + p2)
            diff = p2 - p1
            seg_len = diff.length + 0.10
            yaw = math.atan2(diff.y, diff.x)
            pitch = math.atan2(diff.z, math.hypot(diff.x, diff.y))
            _add_box(bm_tim, mid, (seg_len, 0.14, 0.14), rot_z=yaw, rot_y=-pitch)

    _finalize_bm("SculptedTimberSailsAndGallery", bm_tim, m_cedar)
    details()

def finishes():
    finish('basalt','BasaltPlinth','47505d',.701,.034,'tuff',4.777,106)
    finish('iron','CastIronFrame','363038',.329,.623,'bronze',2.523,77,.063)
    finish('stone','WeatheredLimestone','d9c699',.725,.024,'block',4.541,154)
    finish('copper','PatinatedCopper','217366',.379,.526,'verdigris',4.584,128,.165)
    finish('cedar','OiledCedarTimber','8a4226',.451,.013,'timber',2.971,89)
    finish('amber','WarmAmberLantern','ffbb59',.219,.071,'glass',2.597,73,.219,(1.,.512,.181,1.076))
    finish('glass','SmokedArchGlass','163a50',.177,.329,'glass',2.657,79,.532)
    finish('cloth','WeatheredCanvasSailcloth','efcc86',.715,.014,'canvas',1.953,123)


def details():
    group('Stone steps to the mill')
    stair=[(-13.84,.0),(-10.281,.0),(-10.281,2.019)]
    for j in range(10,-1,-1):
        front=-13.84+.323*j
        stair.append((front,.18355*(j+1)))
        if j>0:
            stair.append((front,.18355*j))
    sheet('basalt',stair,-1.867,3.734)
    place([(0.,0.,0.,3*pi/4)])
    group('Cross-braced mill doors')
    for s in (-1,1):
        block('cedar',s*.558,-10.164,1.966,1.016,.193,2.917)
        rod('iron',(s*.112,-10.297,2.157),(s*.978,-10.297,3.766),.082,4)
        block('glass',s*.558,-10.274,3.99,.78,.081,.743)
    arch('iron',0,-10.278,4.543,1.163,1.161,.137,.322,15)
    sheet('amber',[(1.178*cos(j*pi/12),4.538+1.162*sin(j*pi/12)) for j in range(13)],-10.092,.563)
    place([(0.,0.,0.,pi/4)])
    group('Mullions and deep copper shutters')
    for z,r in ((11.,7.05),(20.5,6.65),(30.5,6.20)):
        block('iron',0,-r-.381,z,.132,.144,3.384)
        for h in (1.185,2.438):
            block('iron',0,-r-.381,z+h,2.047,.124,.121)
        for s in (-1,1):
            block('copper',s*1.737,-r-.28,z+.162,.803,.319,2.357,.092,s*.129)
            for h in (.521,2.171):
                block('iron',s*1.577,-r-.452,z+h,.946,.159,.128)
    place([(0.,0.,0.,j*pi/2) for j in range(4)])

    group('Copper dome standing seams')
    sweep('iron',[(0,-r,z) for r,z in ((3.564,53.51),(3.463,55.21),(2.77,57.1),
                                       (1.47,58.65),(.289,59.285))],.062,5)
    sweep('iron',[(0,-r,z) for r,z in ((6.031,42.597),(6.761,43.211),(6.341,45.03),
                                       (5.639,47.2),(4.684,49.4),(3.607,50.02))],.103,5)
    place([(0.,0.,0.,j*pi/4) for j in range(8)])

    # Rotate into the mill's fixed bearing after sculpting the windward face.
    # Each panel twists on its spar, billows between stays and has bound hems.
    group('Cambered sails and offset hank lines')
    hub=8.643
    def blade(a,r,u,slack=.0):
        span=(r-1.954)/9.117
        tang=-.243+u*(1.543+1.013*span)+.219*span*span
        lofted=.279*(1.26-span)*(u-.17)+.341*sin(pi*u)*sin(pi*span)+.132
        return (r*cos(a)-tang*sin(a),-hub-lofted-slack,36.2+r*sin(a)+tang*cos(a))
    for b in range(4):
        a=b*pi/2+pi*.317
        spar=[(r*cos(a),-hub,36.2+r*sin(a)) for r in (.11,11.423)]
        rod('cedar',spar[0],spar[1],.196,8)
        rows=[]
        for j in range(19):
            r=1.954+9.117*j/18
            row=[blade(a,r,i/6,.019) for i in range(7)]
            row.extend(blade(a,r,i/6,-.019) for i in range(6,-1,-1))
            rows.append(row[::-1])
        loft('cloth',rows,True)
        for u in (0.,1.):
            sweep('cedar',[blade(a,1.954+9.117*j/14,u,.043) for j in range(15)],.079,6)
        sweep('iron',[blade(a,1.954+9.117*j/14,.783,.052) for j in range(15)],.038,5)
        for j in range(10):
            r=1.954+9.117*j/9
            sweep('cedar',[blade(a,r,u,-.063) for u in (-.049,.261,.571,.881,1.097)],.069,4,False)
        rod('iron',blade(a,1.962,1.),(1.16*cos(a),-hub,36.2+1.16*sin(a)),.067,6)
        rod('cedar',spar[1],blade(a,11.063,1.02),.078,5)
    place([(0.,0.,0.,pi/4)])
    group('Bolted iron nave')
    rod('iron',(0,-8.472,36.2),(0,-9.127,36.2),1.066,24)
    rod('copper',(0,-9.034,36.2),(0,-9.356,36.2),.675,16)
    rod('iron',(0,-9.213,36.2),(0,-9.62,36.2),.285,10)
    for j in range(12):
        x=.877*cos(j*pi/6)
        z=36.2+.877*sin(j*pi/6)
        rod('copper',(x,-9.078,z),(x,-9.27,z),.095,6)
    place([(0.,0.,0.,pi/4)])


    group('Inclined stair brackets')
    for j in range(6,193,9):
        t=j/192
        a=-.587+t*2.65*pi
        r=7.45-t*1.95+1.293*max(0.,1.-t/.158)
        z=2.15+t*37.35
        x,y=cos(a),sin(a)
        rod('iron',(x*(r-.362),y*(r-.362),z-1.276),(x*(r+1.689),y*(r+1.689),z-.094),.091,5)
        rod('iron',(x*(r-.361),y*(r-.361),z-.107),(x*(r+1.835),y*(r+1.835),z-.103),.086,5)
    place()
    group('Brass pennant vane in the lee')
    turn('iron',0,0,[(.331,59.013),(.319,59.401),(.106,59.78),(.099,61.57),(.048,61.876)],10)
    rod('iron',(-2.,0.,60.661),(2.817,0.,60.661),.088,6)
    sheet('copper',[(-2.537,60.661),(-1.227,60.125),(-1.531,60.661),(-1.227,61.216)],-.077,.154)
    sheet('cedar',[(1.163,60.319),(3.253,59.838),(2.641,60.661),(3.253,61.484),(1.163,61.013)],-.081,.162)
    place([(0.,0.,0.,.393)])


if __name__ == "__main__":
    build()
