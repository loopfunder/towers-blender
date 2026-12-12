"""
Harbor Lantern Pavilion. Blender kit refinement.
Original public model SHA-256 34916747b84f2fb46f6bd057e4cae96a383226643e2d0a2f121531284477962a.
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


def _finalize_bm(name, bm, mat, location=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0)):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    map_courses(bm,mat)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = Vector(location)
    obj.rotation_euler = rotation
    obj.data.materials.append(mat)
    bpy.context.collection.objects.link(obj)
    return obj


def _make_beveled_box(name, center, size, mat, bevel=0.06, segments=1):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector(size), verts=bm.verts)
    if bevel > 0.0:
        bmesh.ops.bevel(
            bm,
            geom=list(bm.edges),
            offset=bevel,
            segments=segments,
            affect="EDGES",
            clamp_overlap=True,
        )
    return _finalize_bm(name, bm, mat, location=center)


def _make_prism(name, z0, z1, r_bot, r_top, sides, mat, rot_z=0.0, bevel=0.04, center_xy=(0.0, 0.0)):
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=sides,
        radius1=r_bot,
        radius2=r_top,
        depth=z1 - z0,
    )
    if bevel > 0.0:
        bmesh.ops.bevel(
            bm,
            geom=list(bm.edges),
            offset=bevel,
            segments=1,
            affect="EDGES",
            clamp_overlap=True,
        )
    if rot_z != 0.0:
        bmesh.ops.rotate(bm, verts=bm.verts, matrix=Matrix.Rotation(rot_z, 3, "Z"))
    return _finalize_bm(
        name,
        bm,
        mat,
        location=(center_xy[0], center_xy[1], 0.5 * (z0 + z1)),
    )


def _add_box_to_bm(bm, center, size, rot_z=0.0, bevel=0.02):
    sub = bmesh.new()
    bmesh.ops.create_cube(sub, size=1.0)
    bmesh.ops.scale(sub, vec=Vector(size), verts=sub.verts)
    if bevel > 0.0:
        bmesh.ops.bevel(
            sub,
            geom=list(sub.edges),
            offset=bevel,
            segments=1,
            affect="EDGES",
            clamp_overlap=True,
        )
    xf = Matrix.Translation(Vector(center)) @ Matrix.Rotation(rot_z, 4, "Z")
    bmesh.ops.transform(sub, matrix=xf, verts=sub.verts)
    tmp_mesh = bpy.data.meshes.new("_tmp_sub")
    sub.to_mesh(tmp_mesh)
    sub.free()
    bm.from_mesh(tmp_mesh)
    bpy.data.meshes.remove(tmp_mesh)


def _make_lathe(name, profile_rz, mat, steps=16, center_xy=(0.0, 0.0)):
    bm = bmesh.new()
    rings = []
    for r, z in profile_rz:
        if r <= 1e-4:
            rings.append((None, z))
        else:
            ring = []
            for k in range(steps):
                ang = 2.0 * math.pi * k / steps
                ring.append(bm.verts.new((math.cos(ang) * r, math.sin(ang) * r, z)))
            rings.append((ring, z))

    for i in range(len(rings) - 1):
        r0, z0 = rings[i]
        r1, z1 = rings[i + 1]
        if r0 is None and r1 is not None:
            pole = bm.verts.new((0.0, 0.0, z0))
            for k in range(steps):
                bm.faces.new((pole, r1[(k + 1) % steps], r1[k]))
        elif r0 is not None and r1 is None:
            pole = bm.verts.new((0.0, 0.0, z1))
            for k in range(steps):
                bm.faces.new((r0[k], r0[(k + 1) % steps], pole))
        elif r0 is not None and r1 is not None:
            for k in range(steps):
                kn = (k + 1) % steps
                bm.faces.new((r0[k], r0[kn], r1[kn], r1[k]))

    first_r, first_z = rings[0]
    if first_r is not None:
        pole_b = bm.verts.new((0.0, 0.0, first_z))
        for k in range(steps):
            bm.faces.new((pole_b, first_r[(k + 1) % steps], first_r[k]))
    last_r, last_z = rings[-1]
    if last_r is not None:
        pole_t = bm.verts.new((0.0, 0.0, last_z))
        for k in range(steps):
            bm.faces.new((last_r[k], last_r[(k + 1) % steps], pole_t))

    return _finalize_bm(name, bm, mat, location=(center_xy[0], center_xy[1], 0.0))


def _make_arch(name, center_xyz, rot_z, span, height, depth, thick, mat, segments=10):
    bm = bmesh.new()
    half = span * 0.5
    spring_z = height - (half + thick)
    inner_pts = [(-half, 0.0), (-half, spring_z)]
    outer_pts = [(-(half + thick), 0.0), (-(half + thick), spring_z)]
    for i in range(1, segments):
        ang = math.pi - (math.pi * i / segments)
        inner_pts.append((math.cos(ang) * half, spring_z + math.sin(ang) * half))
        outer_pts.append((math.cos(ang) * (half + thick), spring_z + math.sin(ang) * (half + thick)))
    inner_pts.extend([(half, spring_z), (half, 0.0)])
    outer_pts.extend([(half + thick, spring_z), (half + thick, 0.0)])

    hy = depth * 0.5
    f_in = [bm.verts.new((x, -hy, z)) for (x, z) in inner_pts]
    f_out = [bm.verts.new((x, -hy, z)) for (x, z) in outer_pts]
    b_in = [bm.verts.new((x, hy, z)) for (x, z) in inner_pts]
    b_out = [bm.verts.new((x, hy, z)) for (x, z) in outer_pts]

    n = len(inner_pts)
    for i in range(n - 1):
        bm.faces.new((f_in[i], f_out[i], f_out[i + 1], f_in[i + 1]))
        bm.faces.new((b_in[i + 1], b_out[i + 1], b_out[i], b_in[i]))
        bm.faces.new((f_out[i], b_out[i], b_out[i + 1], f_out[i + 1]))
        bm.faces.new((b_in[i], f_in[i], f_in[i + 1], b_in[i + 1]))
    bm.faces.new((f_in[0], b_in[0], b_out[0], f_out[0]))
    bm.faces.new((f_out[-1], b_out[-1], b_in[-1], f_in[-1]))

    return _finalize_bm(name, bm, mat, location=center_xyz, rotation=(0.0, 0.0, rot_z))


def _make_oct_ring(name, r_mid, width, z0, z1, mat, bevel=0.02):
    bm = bmesh.new()
    h = z1 - z0
    zc = 0.5 * (z0 + z1)
    side_len = 2.0 * r_mid * math.tan(math.pi / 8.0) + width * 0.65
    for k in range(8):
        ang = k * (math.pi / 4.0)
        cx = math.cos(ang) * r_mid
        cy = math.sin(ang) * r_mid
        _add_box_to_bm(bm, (cx, cy, zc), (width, side_len, h), rot_z=ang, bevel=bevel)
    return _finalize_bm(name, bm, mat)


def _make_cap_rib_segment(name, pts_rz, thick, mat):
    bm = bmesh.new()
    for k in range(8):
        ang = k * (math.pi / 4.0) + math.pi / 8.0
        for i in range(len(pts_rz) - 1):
            r0, z0 = pts_rz[i]
            r1, z1 = pts_rz[i + 1]
            rm = 0.5 * (r0 + r1)
            zm = 0.5 * (z0 + z1)
            dr = r1 - r0
            dz = z1 - z0
            seg_len = math.hypot(dr, dz) + 0.06
            tilt = math.atan2(dr, dz)
            sub = bmesh.new()
            bmesh.ops.create_cube(sub, size=1.0)
            bmesh.ops.scale(sub, vec=Vector((thick, thick, seg_len)), verts=sub.verts)
            xf = (
                Matrix.Rotation(ang, 4, "Z")
                @ Matrix.Translation(Vector((rm, 0.0, zm)))
                @ Matrix.Rotation(tilt, 4, "Y")
            )
            bmesh.ops.transform(sub, matrix=xf, verts=sub.verts)
            tmp_m = bpy.data.meshes.new("_tmp_rib")
            sub.to_mesh(tmp_m)
            sub.free()
            bm.from_mesh(tmp_m)
            bpy.data.meshes.remove(tmp_m)
    return _finalize_bm(name, bm, mat)


def build():
    prepare()
    finishes()

    m_iron = _MATS['iron']
    m_amber = _MATS['amber']
    m_bronze = _MATS['bronze']
    m_stone = _MATS['stone']
    m_basalt = _MATS['basalt']
    m_glass = _MATS['glass']

    pi8 = math.pi / 8.0

    # Plinth & Entry Steps
    _make_prism("PlinthBaseOct", 0.0, 1.30, 11.40, 11.40, 8, m_basalt, rot_z=pi8, bevel=0.06)
    _make_prism("PlinthUpperOct", 1.15, 2.45, 10.10, 10.10, 8, m_basalt, rot_z=pi8, bevel=0.06)

    # Podium
    _make_prism("PodiumGlassCore", 2.30, 13.00, 7.65, 7.65, 8, m_glass, rot_z=pi8, bevel=0.04)

    for sx in (1, -1):
        for sy_gl in (1, -1):
            y_bl = -sy_gl
            _make_beveled_box(
                f"CornerShoe_{sx}_{sy_gl}", (sx * 6.55, y_bl * 6.55, 2.04), (4.05, 4.05, 4.08), m_basalt, bevel=0.06
            )
            _make_beveled_box(
                f"CornerPier_{sx}_{sy_gl}", (sx * 6.45, y_bl * 6.45, 7.80), (3.70, 3.70, 10.80), m_stone, bevel=0.08
            )
            _make_beveled_box(
                f"CornerButtress_{sx}_{sy_gl}", (sx * 7.55, y_bl * 7.55, 6.40), (1.95, 1.95, 8.20), m_stone, bevel=0.06
            )
            _make_beveled_box(
                f"PierCapStone_{sx}_{sy_gl}", (sx * 6.50, y_bl * 6.50, 13.70), (4.10, 4.10, 0.82), m_stone, bevel=0.06
            )
            _make_beveled_box(
                f"PierCapBronze_{sx}_{sy_gl}", (sx * 6.50, y_bl * 6.50, 14.22), (3.65, 3.65, 0.42), m_bronze, bevel=0.05
            )
            urn_prof = [
                (0.92, 14.35),
                (0.95, 14.65),
                (0.55, 14.95),
                (0.88, 15.45),
                (0.75, 15.95),
                (0.32, 16.35),
                (0.05, 16.65),
            ]
            _make_lathe(f"CornerUrn_{sx}_{sy_gl}", urn_prof, m_bronze, steps=12, center_xy=(sx * 6.55, y_bl * 6.55))

    arch_dirs = [
        (0, 0.0, -1.0, 0.0),
        (1, 1.0, 0.0, math.pi * 0.5),
        (2, 0.0, 1.0, math.pi),
        (3, -1.0, 0.0, -math.pi * 0.5),
    ]
    for a_idx, dx, dy, rz in arch_dirs:
        _make_arch(
            f"PodiumArch_{a_idx}",
            (dx * 7.60, dy * 7.60, 2.30),
            rz,
            span=4.90,
            height=9.12,
            depth=1.45,
            thick=0.72,
            mat=m_stone,
            segments=10,
        )
        tx = -dy
        ty = dx
        for m_lbl, m_off in (("0.0", 0.0), ("1.2", 1.25), ("-1.2", -1.25)):
            mx = dx * 7.25 + tx * m_off
            my = dy * 7.25 + ty * m_off
            msz = (0.24, 0.18, 7.80) if abs(dx) > 0.5 else (0.18, 0.24, 7.80)
            _make_beveled_box(f"ArchMullion_{a_idx}_{m_lbl}", (mx, my, 6.25), msz, m_iron, bevel=0.0)
        tsz = (0.28, 5.10, 0.24) if abs(dx) > 0.5 else (5.10, 0.28, 0.24)
        _make_beveled_box(f"ArchTransom_{a_idx}", (dx * 7.28, dy * 7.28, 7.60), tsz, m_iron, bevel=0.0)

    _make_prism("PodiumCorbel", 11.90, 12.75, 11.18, 12.30, 4, m_stone, rot_z=math.pi * 0.25, bevel=0.04)
    _make_prism("PodiumCornice", 12.525, 13.675, 9.40, 9.40, 8, m_stone, rot_z=pi8, bevel=0.05)

    # Shaft
    _make_prism("ShaftGlassCore", 13.50, 23.00, 5.85, 5.85, 8, m_glass, rot_z=pi8, bevel=0.04)
    _make_prism("ShaftBronzeBelt", 17.92, 18.48, 6.55, 6.55, 8, m_bronze, rot_z=pi8, bevel=0.04)

    bm_pil = bmesh.new()
    for k in range(8):
        ang = k * (math.pi / 4.0) + pi8
        _add_box_to_bm(bm_pil, (math.cos(ang) * 6.02, math.sin(ang) * 6.02, 18.25), (1.05, 1.05, 9.60), rot_z=ang, bevel=0.05)
    _finalize_bm("ShaftPilaster", bm_pil, m_stone)

    bm_rib = bmesh.new()
    for k in range(8):
        ang = k * (math.pi / 4.0)
        _add_box_to_bm(bm_rib, (math.cos(ang) * 5.82, math.sin(ang) * 5.82, 18.25), (0.24, 0.20, 9.40), rot_z=ang, bevel=0.02)
    _finalize_bm("ShaftIronRib", bm_rib, m_iron)

    # Gallery & Balustrade
    _make_prism("GalleryUnderBelt", 22.30, 23.00, 6.90, 6.90, 8, m_stone, rot_z=pi8, bevel=0.04)

    bm_corb = bmesh.new()
    for k in range(8):
        ang = k * (math.pi / 4.0) + pi8
        sub = bmesh.new()
        bmesh.ops.create_cube(sub, size=1.0)
        for v in sub.verts:
            if v.co.z < 0:
                v.co.x = -0.3 + (v.co.x + 0.5) * 0.65
            else:
                v.co.x = -0.3 + (v.co.x + 0.5) * 1.90
            v.co.y *= 0.60
            v.co.z = 22.40 + v.co.z * 1.30
        xf = Matrix.Rotation(ang, 4, "Z") @ Matrix.Translation(Vector((5.95, 0.0, 0.0)))
        bmesh.ops.transform(sub, matrix=xf, verts=sub.verts)
        tmp_m = bpy.data.meshes.new("_tmp_corb")
        sub.to_mesh(tmp_m)
        sub.free()
        bm_corb.from_mesh(tmp_m)
        bpy.data.meshes.remove(tmp_m)
    _finalize_bm("GalleryCorbel", bm_corb, m_stone)

    _make_prism("GalleryDeckSlab", 22.89, 23.81, 8.20, 8.20, 8, m_stone, rot_z=pi8, bevel=0.06)

    _make_oct_ring("BalustradeBotRail", 6.70, 0.24, 23.74, 23.98, m_iron, bevel=0.02)
    _make_oct_ring("BalustradeTopRail", 6.70, 0.20, 25.14, 25.30, m_iron, bevel=0.02)

    bm_newel = bmesh.new()
    bm_fin = bmesh.new()
    for k in range(8):
        ang = k * (math.pi / 4.0) + pi8
        nx, ny = math.cos(ang) * 7.22, math.sin(ang) * 7.22
        _add_box_to_bm(bm_newel, (nx, ny, 24.55), (0.36, 0.36, 1.72), rot_z=ang, bevel=0.03)
        sub = bmesh.new()
        bmesh.ops.create_cone(sub, cap_ends=True, cap_tris=False, segments=8, radius1=0.22, radius2=0.04, depth=0.60)
        bmesh.ops.transform(sub, matrix=Matrix.Translation(Vector((nx, ny, 25.65))), verts=sub.verts)
        tmp_m = bpy.data.meshes.new("_tmp_fin")
        sub.to_mesh(tmp_m)
        sub.free()
        bm_fin.from_mesh(tmp_m)
        bpy.data.meshes.remove(tmp_m)
    _finalize_bm("BalustradeNewel", bm_newel, m_iron)
    _finalize_bm("NewelFinial", bm_fin, m_bronze)

    for b_idx, t_off in ((0, 0.0), (1, -1.45), (2, 1.45)):
        bm_bal = bmesh.new()
        for k in range(8):
            ang = k * (math.pi / 4.0)
            bx = math.cos(ang) * 6.70 - math.sin(ang) * t_off
            by = math.sin(ang) * 6.70 + math.cos(ang) * t_off
            sub = bmesh.new()
            bmesh.ops.create_cone(sub, cap_ends=True, cap_tris=False, segments=8, radius1=0.10, radius2=0.08, depth=1.50)
            bmesh.ops.transform(sub, matrix=Matrix.Translation(Vector((bx, by, 24.525))), verts=sub.verts)
            tmp_m = bpy.data.meshes.new("_tmp_bal")
            sub.to_mesh(tmp_m)
            sub.free()
            bm_bal.from_mesh(tmp_m)
            bpy.data.meshes.remove(tmp_m)
        _finalize_bm(f"TurnedBaluster_{b_idx}", bm_bal, m_iron)

    bm_cb = bmesh.new()
    bm_cc = bmesh.new()
    bm_col = bmesh.new()
    for k in range(8):
        ang = k * (math.pi / 4.0) + pi8
        cx, cy = math.cos(ang) * 6.15, math.sin(ang) * 6.15
        _add_box_to_bm(bm_cb, (cx, cy, 24.05), (0.90, 0.90, 0.65), rot_z=ang, bevel=0.04)
        _add_box_to_bm(bm_cc, (cx, cy, 29.35), (0.96, 0.96, 0.56), rot_z=ang, bevel=0.04)
        sub = bmesh.new()
        bmesh.ops.create_cone(sub, cap_ends=True, cap_tris=False, segments=12, radius1=0.38, radius2=0.32, depth=6.10)
        bmesh.ops.transform(sub, matrix=Matrix.Translation(Vector((cx, cy, 26.65))), verts=sub.verts)
        tmp_m = bpy.data.meshes.new("_tmp_col")
        sub.to_mesh(tmp_m)
        sub.free()
        bm_col.from_mesh(tmp_m)
        bpy.data.meshes.remove(tmp_m)
    _finalize_bm("GalleryColBase", bm_cb, m_basalt)
    _finalize_bm("GalleryColCap", bm_cc, m_bronze)
    _finalize_bm("GalleryColumn", bm_col, m_stone)

    _make_prism("GalleryEntablature", 29.375, 30.525, 7.25, 7.25, 8, m_stone, rot_z=pi8, bevel=0.05)

    # Beacon & Bronze Cap
    _make_prism("BeaconAmberCore", 23.65, 29.85, 3.95, 3.95, 8, m_amber, rot_z=pi8, bevel=0.02)

    bm_post = bmesh.new()
    for k in range(8):
        ang = k * (math.pi / 4.0) + pi8
        _add_box_to_bm(bm_post, (math.cos(ang) * 4.00, math.sin(ang) * 4.00, 26.75), (0.24, 0.24, 6.30), rot_z=ang, bevel=0.02)
    _finalize_bm("BeaconCagePost", bm_post, m_iron)

    for z_ring, r_name in ((25.25, "BeaconCageRing_25.2"), (26.75, "BeaconCageRing_26.8"), (28.25, "BeaconCageRing_28.2")):
        _make_prism(r_name, z_ring - 0.10, z_ring + 0.10, 4.14, 4.14, 8, m_iron, rot_z=pi8, bevel=0.02)

    _make_prism("CapBronzeCollar", 30.40, 30.90, 6.60, 6.60, 8, m_bronze, rot_z=pi8, bevel=0.04)

    # Faceted 8-sided curved dome
    bm_dome = bmesh.new()
    dome_prof = [
        (6.35, 30.75),
        (5.75, 32.00),
        (4.70, 33.10),
        (3.40, 34.05),
        (1.42, 34.90),
    ]
    d_rings = []
    for r, z in dome_prof:
        ring = []
        for k in range(8):
            ang = k * (math.pi / 4.0) + pi8
            ring.append(bm_dome.verts.new((math.cos(ang) * r, math.sin(ang) * r, z)))
        d_rings.append(ring)
    for i in range(len(d_rings) - 1):
        for k in range(8):
            kn = (k + 1) % 8
            bm_dome.faces.new((d_rings[i][k], d_rings[i][kn], d_rings[i + 1][kn], d_rings[i + 1][k]))
    pb = bm_dome.verts.new((0.0, 0.0, 30.75))
    pt = bm_dome.verts.new((0.0, 0.0, 34.90))
    for k in range(8):
        kn = (k + 1) % 8
        bm_dome.faces.new((pb, d_rings[0][kn], d_rings[0][k]))
        bm_dome.faces.new((d_rings[-1][k], d_rings[-1][kn], pt))
    _finalize_bm("BronzeBeaconCap", bm_dome, m_bronze)

    _make_cap_rib_segment("Ribs on bronze dome",dome_prof,.192,m_iron)
    finial_prof = [
        (1.60, 34.70),
        (1.50, 35.15),
        (0.95, 35.50),
        (0.68, 36.10),
        (0.32, 36.50),
        (0.18, 37.10),
        (0.08, 37.80),
        (0.05, 38.40),
    ]
    _make_lathe("BeaconCupolaFinial", finial_prof, m_bronze, steps=16)
    details()

def finishes():
    finish('iron','WroughtIronGallery','24323a',.423,.606,'bronze',2.6,96)
    finish('amber','AmberBeaconGlass','ebb669',.27,.124,'glass',2.13,92,.3,(1.,.454,.122,.792))
    finish('bronze','AgedBronzeCap','995a2e',.338,.747,'bronze',3.27,128)
    finish('stone','WeatheredLimestone','d4bd91',.753,.018,'block',4.69,160)
    finish('basalt','BasaltPlinth','48484b',.733,.025,'tuff',3.62,128)
    finish('glass','SmokedCurtainGlass','285265',.184,.404,'glass',2.96,104,.52)
    finish('gold','Polished signal brass','d69c42',.264,.801,'bronze',1.284,96)
    finish('sea','Storm-green enamel','186068',.356,.222,'verdigris',2.971,108,.247)


def details():
    faces=[(0,0,0,j*pi/2) for j in range(4)]
    group('Fourteen ascending basalt steps')
    profile=[(-13.991,0.),(-9.153,0.),(-9.153,2.464)]
    for j in range(13,-1,-1):
        front=-13.991+.351*j
        profile.append((front,.176*(j+1)))
        if j>0:
            profile.append((front,.176*j))
    sheet('basalt',profile,-3.414,6.828)
    place([(0,0,0,a+pi/2) for _,_,_,a in faces])

    group('Fanlights and paired harbour doors')
    block('sea',0,-7.254,2.37,4.731,.67,5.914)
    for x in (-2.344,0.,2.344):
        block('gold',x,-7.636,2.432,.134,.161,5.904)
    for z in (2.448,6.533,8.162):
        block('bronze',0,-7.602,z,4.907,.241,.168)
    for s in (-1,1):
        block('glass',s*1.172,-7.639,6.719,1.961,.125,1.262)
        rod('glass',(s*1.172,-7.589,4.853),(s*1.172,-7.779,4.853),.588,11)
        arch('gold',s*1.172,-7.822,4.853,.544,.544,.107,.243,11,0.,tau)
        block('gold',s*.311,-7.696,3.269,.091,.286,1.088)
    sheet('amber',[(2.387*cos(j*pi/12),8.261+2.349*sin(j*pi/12)) for j in range(13)],-7.391,.451)
    for j in range(1,8):
        rod('bronze',(0,-7.419,8.251),(2.435*cos(j*pi/8),-7.419,8.248+2.431*sin(j*pi/8)),.081,4)
    rod('gold',(0,-7.638,8.342),(0,-7.071,8.342),.413,10)
    place(faces)

    group('Refracting rings in the lantern')
    for i in range(4):
        z=23.884+1.5*i
        turn('amber',0,0,[(3.895,z),(4.145,z+.317),(4.119,z+.724),(3.929,z+1.065)],8,pi/8,False)
    place()

    group('Basalt foundation pads and bronze slip plates')
    block('basalt',6.55,-6.55,.0,4.652,4.652,.483,.316,bevel=.093)
    block('bronze',6.55,-6.55,3.839,4.131,4.131,.185,.14)
    for j in range(3):
        x=5.37+1.18*j
        block('iron',x,-8.58,.445,.196,.087,3.427)
        block('iron',8.58,-x,.445,.087,.196,3.427)
    place(faces)


if __name__ == "__main__":
    build()
