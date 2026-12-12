"""
Rotunda Roof Garden. Blender kit refinement.
Original public model SHA-256 160be405610934eb4e17d44745a39d15b96a023bd6ad5c8ef695580cd74982e9.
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
    if kind not in ('glass','satin','marble','rolled'):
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


def _add_cyl(bm, center, r1, r2, height, segs=24, bevel=0.0):
    sub = bmesh.new()
    bmesh.ops.create_cone(sub, cap_ends=True, cap_tris=False, segments=segs, radius1=r1, radius2=r2, depth=height)
    if bevel > 0.0:
        bmesh.ops.bevel(sub, geom=list(sub.edges), offset=bevel, segments=1, affect="EDGES", clamp_overlap=True)
    _merge_sub(bm, sub, Matrix.Translation(Vector(center)))


def _add_lathe(bm, profile_rz, steps=24):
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


def _add_ring_annulus(bm, r_in, r_out, z0, z1, steps=24):
    ring_bi = []
    ring_bo = []
    ring_ti = []
    ring_to = []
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

    m_bronze = _MATS['bronze']
    m_stone = _MATS['stone']
    m_basalt = _MATS['basalt']
    m_foliage = _MATS['foliage']
    m_glass = _MATS['glass']
    m_copper = _MATS['copper']
    m_cedar = _MATS['cedar']
    m_amber = _MATS['amber']

    # 1. BasaltPlinthSteps
    bm_pl = bmesh.new()
    _add_cyl(bm_pl, (0.0, 0.0, 0.698), 11.80, 11.80, 1.396, segs=24)
    _add_cyl(bm_pl, (0.0, 0.0, 1.68), 10.60, 10.60, 1.142, segs=24)
    _add_cyl(bm_pl, (0.0, 0.0, 2.644), 9.81, 9.81, 1.164, segs=24)
    _finalize_bm("BasaltPlinthSteps", bm_pl, m_basalt)

    # 2. LimestoneRotundaDrum
    bm_drum = bmesh.new()
    _add_cyl(bm_drum, (0.0, 0.0, 11.30), 8.60, 8.60, 16.90, segs=24)
    _add_cyl(bm_drum, (0.0, 0.0, 11.00), 9.45, 9.45, 0.85, segs=24)
    _add_cyl(bm_drum, (0.0, 0.0, 19.64), 9.10, 9.88, 1.68, segs=24)
    _finalize_bm("LimestoneRotundaDrum", bm_drum, m_stone)

    # 3. FlutedLimestonePilasters (12 radially arrayed)
    bm_pil = bmesh.new()
    for k in range(12):
        ang = k * (2.0 * math.pi / 12.0)
        ca, sa = math.cos(ang), math.sin(ang)
        _add_box(bm_pil, (ca * 9.05, sa * 9.05, 11.16), (0.95, 0.85, 15.775), rot_z=ang)
        _add_box(bm_pil, (ca * 9.15, sa * 9.15, 3.523), (1.15, 1.05, 1.00), rot_z=ang)
        _add_box(bm_pil, (ca * 9.20, sa * 9.20, 18.70), (1.20, 1.10, 0.70), rot_z=ang)
    _finalize_bm("FlutedLimestonePilasters", bm_pil, m_stone)

    # 4. ArchedWindowSurrounds + 5. BronzeWindowMullions + 6. SmokedGlass + 7. WarmAmberLanternCore
    bm_arch = bmesh.new()
    bm_mul = bmesh.new()
    bm_sg = bmesh.new()
    bm_amb = bmesh.new()
    for k in range(12):
        ang = (k + 0.5) * (2.0 * math.pi / 12.0)
        ca, sa = math.cos(ang), math.sin(ang)
        rz = ang - math.pi * 0.5
        for tier_idx, (z0, h_arch) in enumerate(((3.24, 6.95), (11.35, 5.76))):
            _add_arch(bm_arch, (ca * 8.92, sa * 8.92, z0), rz, span=2.55, height=h_arch, depth=0.95, thick=0.42, segments=6)
            # Mullions inside window bay
            _add_box(bm_mul, (ca * 8.66, sa * 8.66, z0 + 0.45 * h_arch), (0.14, 0.16, h_arch - 0.55), rot_z=rz)
            _add_box(bm_mul, (ca * 8.66, sa * 8.66, z0 + 0.48 * h_arch), (2.40, 0.16, 0.16), rot_z=rz)
            # Alternating smoked & warm amber panes
            pane_bm = bm_sg if (k + tier_idx) % 2 == 0 else bm_amb
            _add_box(pane_bm, (ca * 8.58, sa * 8.58, z0 + 0.461 * h_arch), (2.61, 0.22, h_arch - 0.44), rot_z=rz)

    # Upper conservatory lantern drum & cupola amber core
    _add_cyl(bm_amb, (0.0, 0.0, 23.85), 6.08, 6.08, 3.10, segs=24)
    _add_cyl(bm_amb, (0.0, 0.0, 34.02), 1.56, 1.56, 1.84, segs=16)

    # Hemispherical smoked glass dome
    dome_prof = []
    for i in range(6):
        t = i / 5.0
        phi = t * (math.pi * 0.425)
        dome_prof.append((6.10 * math.cos(phi), 25.00 + 8.65 * math.sin(phi)))
    _add_lathe(bm_sg, dome_prof, steps=24)

    _finalize_bm("ArchedWindowSurrounds", bm_arch, m_stone)
    _finalize_bm("BronzeWindowMullions", bm_mul, m_bronze)
    _finalize_bm("ConservatorySmokedGlass", bm_sg, m_glass)
    _finalize_bm("WarmAmberLanternCore", bm_amb, m_amber)

    # 8. ConservatoryKneewall
    bm_kw = bmesh.new()
    _add_cyl(bm_kw, (0.0, 0.0, 21.06), 6.45, 6.45, 3.12, segs=24)
    _finalize_bm("ConservatoryKneewall", bm_kw, m_stone)

    # 9. RoofGardenPlanters
    bm_plnt = bmesh.new()
    _add_ring_annulus(bm_plnt, 7.45, 8.75, 20.37, 20.846, steps=24)
    _finalize_bm("RoofGardenPlanters", bm_plnt, m_stone)

    # 10. BotanicalGardenShrubs
    bm_shr = bmesh.new()
    for k in range(12):
        ang = k * (2.0 * math.pi / 12.0)
        ca, sa = math.cos(ang), math.sin(ang)
        sub = bmesh.new()
        bmesh.ops.create_icosphere(sub, subdivisions=1, radius=0.68)
        bmesh.ops.scale(sub, vec=Vector((1.05, 1.05, 1.25)), verts=sub.verts)
        _merge_sub(bm_shr, sub, Matrix.Translation(Vector((ca * 8.02, sa * 8.02, 21.02 if k % 2 == 0 else 20.85))))
    _finalize_bm("BotanicalGardenShrubs", bm_shr, m_foliage)

    # 11. SweepingCedarPergola
    bm_perg = bmesh.new()
    for k in range(12):
        ang = (k + 0.5) * (2.0 * math.pi / 12.0)
        ca, sa = math.cos(ang), math.sin(ang)
        _add_box(bm_perg, (ca * 8.15, sa * 8.15, 22.05), (0.28, 0.28, 4.70), rot_z=ang)
        _add_box(bm_perg, (ca * 8.32, sa * 8.32, 24.48), (3.80, 0.24, 0.34), rot_z=ang, rot_y=-0.16)
    _add_ring_annulus(bm_perg, 7.05, 7.35, 23.95, 24.28, steps=24)
    _add_ring_annulus(bm_perg, 8.65, 8.95, 24.20, 24.52, steps=24)
    _finalize_bm("SweepingCedarPergola", bm_perg, m_cedar)

    # 12. AgedBronzeDomeRibsAndFinial (includes base bollards grounded on plinth + dome ribs + top finial)
    bm_dome = bmesh.new()
    for k in range(4):
        ang = k * (math.pi * 0.5) + math.pi * 0.25
        bx, by = math.cos(ang) * 11.40, math.sin(ang) * 11.40
        _add_cyl(bm_dome, (bx, by, 2.057), 0.24, 0.18, 1.56, segs=8)
    for k in range(12):
        ang = k * (2.0 * math.pi / 12.0)
        # Dome rib segments climbing from z=25.00 to 33.41
        for i in range(5):
            phi0 = (i / 5.0) * (math.pi * 0.425)
            phi1 = ((i + 1) / 5.0) * (math.pi * 0.425)
            r0, z0 = 6.22 * math.cos(phi0), 25.00 + 8.65 * math.sin(phi0)
            r1, z1 = 6.22 * math.cos(phi1), 25.00 + 8.65 * math.sin(phi1)
            rm, zm = 0.5 * (r0 + r1), 0.5 * (z0 + z1)
            dr, dz = r1 - r0, z1 - z0
            tilt = math.atan2(dr, dz)
            sub = bmesh.new()
            bmesh.ops.create_cube(sub, size=1.0)
            bmesh.ops.scale(sub, vec=Vector((0.26, 0.26, math.hypot(dr, dz) + 0.12)), verts=sub.verts)
            xf = Matrix.Rotation(ang, 4, "Z") @ Matrix.Translation(Vector((rm, 0.0, zm))) @ Matrix.Rotation(tilt, 4, "Y")
            _merge_sub(bm_dome, sub, xf)
        # Lower drum rib tie down into kneewall
        _add_box(bm_dome, (math.cos(ang) * 6.22, math.sin(ang) * 6.22, 23.80), (0.26, 0.26, 2.60), rot_z=ang)
        # Cupola mullions
        _add_box(bm_dome, (math.cos(ang) * 1.56, math.sin(ang) * 1.56, 34.05), (0.14, 0.14, 1.90), rot_z=ang)
    # Horizontal purlin rings
    for phi_ring in (math.pi * 0.09, math.pi * 0.18, math.pi * 0.28):
        z_ring = 25.00 + 8.65 * math.sin(phi_ring)
        r_ring = 6.18 * math.cos(phi_ring)
        _add_ring_annulus(bm_dome, r_ring - 0.14, r_ring + 0.14, z_ring - 0.12, z_ring + 0.12, steps=24)
    # Finial atop cupola
    _add_lathe(bm_dome, [(0.38, 35.90), (0.30, 36.25), (0.10, 36.55), (0.04, 36.82)], steps=12)
    _finalize_bm("AgedBronzeDomeRibsAndFinial", bm_dome, m_bronze)

    # 13. PatinatedCopperCupolaCap
    bm_cap = bmesh.new()
    _add_lathe(
        bm_cap,
        [(1.92, 34.82), (1.72, 35.15), (1.10, 35.55), (0.45, 35.92), (0.08, 36.12)],
        steps=20,
    )
    _finalize_bm("PatinatedCopperCupolaCap", bm_cap, m_copper)
    details()

def finishes():
    finish('basalt','BasaltPlinth','464d55',.723,.018,'tuff',4.571,112)
    finish('bronze','AgedBronze','bb7c3d',.284,.751,'bronze',2.453,96,.195)
    finish('stone','WeatheredLimestone','e3ce9c',.746,.029,'block',4.131,134)
    finish('copper','PatinatedCopper','24776a',.388,.472,'verdigris',4.813,132,.178)
    finish('cedar','OiledCedarTimber','874425',.46,.015,'timber',2.584,86)
    finish('amber','WarmAmberLantern','f8c779',.235,.129,'glass',2.463,72,.341,(1.,.521,.117,.743))
    finish('glass','SmokedArchGlass','163e52',.168,.373,'glass',4.169,108,.487)
    finish('foliage','BotanicalFoliage','62833a',.693,.0,'tuff',1.241,96)


def details():
    group('Approach to four glazed doors')
    stair=[(-14.144,.0),(-9.297,.0),(-9.297,3.227)]
    for j in range(16,-1,-1):
        front=-14.144+.285*j
        stair.append((front,3.227*(j+1)/17))
        if j>0:
            stair.append((front,3.227*j/17))
    sheet('basalt',stair,-1.946,3.892)
    place([(0,0,0,pi/12+j*pi/2) for j in range(4)])
    group('Hammered copper leaves')
    for s in (-1,1):
        block('copper',s*.689,-8.753,3.224,1.191,.269,3.209)
        block('glass',s*.689,-8.889,4.492,.844,.125,1.611)
        block('bronze',s*.231,-8.897,4.255,.079,.216,.855)
    place([(0,0,0,pi/12+j*pi/2) for j in range(4)])
    group('Fan tracery and glazed sills')
    for spring in (8.495,15.415):
        block('bronze',0,-8.733,spring-.074,2.69,.171,.157)
        for s in (-1,1):
            rod('bronze',(0,-8.751,spring),(s*.983,-8.751,spring+.875),.064,4)
    block('stone',0,-9.011,11.329,3.559,1.133,.314)
    place([(0,0,0,pi/12+j*pi/6) for j in range(12)])

    group('Fluted piers and capital bands')
    for x in (-.314,0,.314):
        rod('stone',(x,-9.491,3.992),(x,-9.491,18.414),.124,5)
    for z in (10.691,18.236):
        block('bronze',0,-9.21,z,1.045,1.174,.163)
    place([(0,0,0,j*pi/6) for j in range(12)])

    group('Palm beds against the pergola')
    for k in range(10):
        a=k*2.3999
        reach=.817+.243*cos(a*3)
        x,y=reach*cos(a),reach*sin(a)
        h=2.417-.939*reach+.54*cos(a*4+.2)
        # Spear leaf with a lifted keel.
        left=(-.354*sin(a)+.48*x,.354*cos(a)+.48*y,h*.507)
        right=(.354*sin(a)+.48*x,-.354*cos(a)+.48*y,h*.507)
        add('foliage',[(.0,.0,-.171),left,right,(x,y,h),(.296*x,.296*y,h*.631),(.682*x,.682*y,h*.466)],
            [(0,2,5),(5,2,3),(3,1,5),(1,0,5),(1,3,4),(3,2,4),(2,0,4),(0,1,4)])
    place([(8.02*cos(j*pi/6),8.02*sin(j*pi/6),20.757,j*pi/6) for j in range(12)])
    group('Copper casings at eaves and gutters')
    for z,r in ((10.608,9.531),(20.269,9.881),(24.896,6.363),(33.061,1.923)):
        drum('copper',0,0,z,r,.145,24,smooth=False)
    place()

    group('Path lights in hand-spun copper')
    drum('amber',0,0,2.759,.291,.807,10)
    turn('copper',0,0,[(.412,3.507),(.412,3.611),(.124,3.845),(.052,4.062)],10)
    for k in range(4):
        a=k*pi/2
        x,y=.291*cos(a),.291*sin(a)
        block('bronze',x,y,2.753,.069,.069,.838)
    place([(11.4*cos(a),11.4*sin(a),0,a) for a in (pi/4,3*pi/4,5*pi/4,7*pi/4)])

    group('Copper-faced planting tubs')
    block('copper',0.,-8.041,20.446,1.471,1.431,.494)
    place([(0,0,0,j*pi/6) for j in range(12)])


if __name__ == "__main__":
    build()
