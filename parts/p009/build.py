"""
The Copper Overture Hall. Blender kit refinement.
Original public model SHA-256 c98db2a13bbbf5615df5fbfe42ee8eeee873c6da7e847826845d9d6eb7e8c773.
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


def _finalize_bm(name, bm, mat, smooth=False):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if smooth:
        for face in bm.faces:
            face.smooth = True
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


def _add_cyl(bm, center, r1, r2, height, segs=24, rot_z=0.0, bevel=0.0):
    sub = bmesh.new()
    bmesh.ops.create_cone(sub, cap_ends=True, cap_tris=False, segments=segs, radius1=r1, radius2=r2, depth=height)
    if bevel > 0.0:
        bmesh.ops.bevel(sub, geom=list(sub.edges), offset=bevel, segments=1, affect="EDGES", clamp_overlap=True)
    xf = Matrix.Translation(Vector(center)) @ Matrix.Rotation(rot_z, 4, "Z")
    _merge_sub(bm, sub, xf)


def _add_ring_annulus(bm, r_in, r_out, z0, z1, steps=36):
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


def _add_lathe(bm, profile_rz, steps=24, center_xy=(0.0, 0.0)):
    cx, cy = center_xy
    rings = []
    for r, z in profile_rz:
        ring = []
        for k in range(steps):
            ang = 2.0 * math.pi * k / steps
            ring.append(bm.verts.new((cx + math.cos(ang) * r, cy + math.sin(ang) * r, z)))
        rings.append((ring, z))
    for i in range(len(rings) - 1):
        r0, _ = rings[i]
        r1, _ = rings[i + 1]
        for k in range(steps):
            kn = (k + 1) % steps
            bm.faces.new((r0[k], r0[kn], r1[kn], r1[k]))
    pb = bm.verts.new((cx, cy, rings[0][1]))
    pt = bm.verts.new((cx, cy, rings[-1][1]))
    for k in range(steps):
        kn = (k + 1) % steps
        bm.faces.new((pb, rings[0][0][kn], rings[0][0][k]))
        bm.faces.new((rings[-1][0][k], rings[-1][0][kn], pt))


def _add_scalloped_shell_tier(bm, z0, z1, r_base, r_belly, r_in_wall, segs=48, rings_z=8):
    # Closed thick scalloped drum tier (outer wavy surface + inner cylinder wall + top/bottom caps)
    outer_rings = []
    inner_rings = []
    for rz_i in range(rings_z + 1):
        v = rz_i / rings_z
        z = z0 + v * (z1 - z0)
        bulge = math.sin(v * math.pi)
        ring_o = []
        ring_i = []
        for k in range(segs):
            ang = 2.0 * math.pi * k / segs
            scallop = 0.55 * abs(math.sin(6.0 * ang)) + 0.14 * math.sin(24.0 * ang)
            ro = r_base + bulge * (r_belly - r_base) + scallop * (0.45 + 0.55 * bulge)
            ca, sa = math.cos(ang), math.sin(ang)
            ring_o.append(bm.verts.new((ca * ro, sa * ro, z)))
            ring_i.append(bm.verts.new((ca * r_in_wall, sa * r_in_wall, z)))
        outer_rings.append(ring_o)
        inner_rings.append(ring_i)

    for rz_i in range(rings_z):
        ro0, ro1 = outer_rings[rz_i], outer_rings[rz_i + 1]
        ri0, ri1 = inner_rings[rz_i], inner_rings[rz_i + 1]
        for k in range(segs):
            kn = (k + 1) % segs
            bm.faces.new((ro0[k], ro0[kn], ro1[kn], ro1[k]))
            bm.faces.new((ri1[k], ri1[kn], ri0[kn], ri0[k]))
    for k in range(segs):
        kn = (k + 1) % segs
        bm.faces.new((outer_rings[0][kn], outer_rings[0][k], inner_rings[0][k], inner_rings[0][kn]))
        bm.faces.new((inner_rings[-1][kn], inner_rings[-1][k], outer_rings[-1][k], outer_rings[-1][kn]))


def _add_crown_shell(bm, z_bot, r_bot, thick, segs=60, rings_z=12):
    # Closed thick diagonally-soaring flared crown shell peaking at 84.8 m on (+X, +Y_bl) = (+X, -Z_gl)
    outer_rings = []
    inner_rings = []
    for rz_i in range(rings_z + 1):
        v = rz_i / rings_z
        ring_o = []
        ring_i = []
        for k in range(segs):
            ang = 2.0 * math.pi * k / segs
            # Peak along ang = pi/4 (+X, +Y_bl -> +X, -Z_gl)
            peak_fac = 0.5 + 0.5 * math.cos(ang - math.pi * 0.25)
            z_top = 74.2 + 10.6 * (peak_fac ** 1.35)
            z = z_bot + v * (z_top - z_bot)
            flare = 0.65 * (v ** 1.4) + 3.05 * (v ** 1.6) * peak_fac
            scallop = 0.35 * abs(math.sin(6.0 * ang)) + 0.10 * math.sin(24.0 * ang)
            ro = r_bot + flare + scallop
            ri = ro - thick
            ca, sa = math.cos(ang), math.sin(ang)
            ring_o.append(bm.verts.new((ca * ro, sa * ro, z)))
            ring_i.append(bm.verts.new((ca * ri, sa * ri, z)))
        outer_rings.append(ring_o)
        inner_rings.append(ring_i)

    for rz_i in range(rings_z):
        ro0, ro1 = outer_rings[rz_i], outer_rings[rz_i + 1]
        ri0, ri1 = inner_rings[rz_i], inner_rings[rz_i + 1]
        for k in range(segs):
            kn = (k + 1) % segs
            bm.faces.new((ro0[k], ro0[kn], ro1[kn], ro1[k]))
            bm.faces.new((ri1[k], ri1[kn], ri0[kn], ri0[k]))
    for k in range(segs):
        kn = (k + 1) % segs
        bm.faces.new((outer_rings[0][kn], outer_rings[0][k], inner_rings[0][k], inner_rings[0][kn]))
        bm.faces.new((inner_rings[-1][kn], inner_rings[-1][k], outer_rings[-1][k], outer_rings[-1][kn]))


def build():
    prepare()
    finishes()

    m_basalt = _MATS['basalt']
    m_copper = _MATS['copper']
    m_bronze = _MATS['bronze']
    m_steel = _MATS['steel']
    m_amber = _MATS['amber']
    m_glass = _MATS['glass']
    m_stone = _MATS['stone']

    # 2. PlazaP_BasaltConcertPlaza
    bm_pl = bmesh.new()
    _add_cyl(bm_pl, (0.0, 0.0, 0.421), 13.17, 13.17, .842, segs=36, bevel=0.04)
    _add_cyl(bm_pl, (0.0, 0.0, 1.477), 11.95, 11.95, 1.462, segs=36, bevel=0.04)
    _finalize_bm("PlazaP_BasaltConcertPlaza", bm_pl, m_basalt)

    # 3. PlazaTrimBand
    bm_pt = bmesh.new()
    _add_cyl(bm_pt, (0.0, 0.0, 2.79), 11.30, 11.30, 1.47, segs=36, bevel=0.03)
    _finalize_bm("PlazaTrimBand", bm_pt, m_stone)

    # 4. FoyerGlassDrum
    bm_fg = bmesh.new()
    _add_cyl(bm_fg, (0.0, 0.0, 12.80), 9.567, 9.567, 19.80, segs=32)
    _finalize_bm("FoyerGlassDrum", bm_fg, m_glass, smooth=True)

    # 5. FoyerAmberLancet
    bm_fal = bmesh.new()
    for k in range(12):
        ang = (k + 0.5) * (2.0 * math.pi / 12.0)
        _add_box(bm_fal, (math.cos(ang) * 9.60, math.sin(ang) * 9.60, 11.40), (0.35, 1.80, 15.20), rot_z=ang)
    _finalize_bm("FoyerAmberLancet", bm_fal, m_amber)

    # 6. FoyerS_BlackenedSteelFrame
    bm_fs = bmesh.new()
    for k in range(24):
        ang = k * (2.0 * math.pi / 24.0)
        _add_box(bm_fs, (math.cos(ang) * 9.75, math.sin(ang) * 9.75, 12.60), (0.28, 0.20, 19.20), rot_z=ang)
    for zr in (3.20, 7.80, 12.60, 17.40, 22.00):
        _add_ring_annulus(bm_fs, 9.45, 9.95, zr - 0.14, zr + 0.14, steps=36)
    _finalize_bm("FoyerS_BlackenedSteelFrame", bm_fs, m_steel)

    # 7. FoyerRibPedestal & 8. FoyerBronzeRib
    bm_ped = bmesh.new()
    bm_frib = bmesh.new()
    for k in range(12):
        ang = k * (2.0 * math.pi / 12.0)
        ca, sa = math.cos(ang), math.sin(ang)
        _add_box(bm_ped, (ca * 11.15, sa * 11.15, 4.60), (1.30, 0.90, 3.60), rot_z=ang, bevel=0.04)
        # Sweeping tapered bronze rib from (r=11.40, z=2.95) up to (r=8.95, z=23.20)
        r0, z0 = 11.45, 2.95
        r1, z1 = 8.95, 23.20
        rm, zm = 0.5 * (r0 + r1), 0.5 * (z0 + z1)
        dr, dz = r1 - r0, z1 - z0
        tilt = math.atan2(dr, dz)
        sub = bmesh.new()
        bmesh.ops.create_cube(sub, size=1.0)
        bmesh.ops.scale(sub, vec=Vector((0.75, 0.55, math.hypot(dr, dz) + 0.20)), verts=sub.verts)
        bmesh.ops.bevel(sub, geom=list(sub.edges), offset=0.04, segments=1, affect="EDGES", clamp_overlap=True)
        xf = Matrix.Rotation(ang, 4, "Z") @ Matrix.Translation(Vector((rm, 0.0, zm))) @ Matrix.Rotation(tilt, 4, "Y")
        _merge_sub(bm_frib, sub, xf)
    _finalize_bm("FoyerRibPedestal", bm_ped, m_stone)
    _finalize_bm("FoyerBronzeRib", bm_frib, m_bronze)

    # 9. EntryM_BrushedAcousticBronze, 10. EntryM_PatinatedCopperShell, 11. Marque_BrushedAcousticBronze (+/-Y_bl)
    bm_emb = bmesh.new()
    bm_emc = bmesh.new()
    bm_marq = bmesh.new()
    for sy in (-1.0, 1.0):
        _add_box(bm_emb, (0.0, sy * 11.15, 8.50), (10.45, 4.48, 0.26), bevel=0.02)
        _add_box(bm_emc, (0.0, sy * 11.05, 8.85), (10.20, 4.30, 0.64), bevel=0.04)
        for tx in (-3.60, 0.0, 3.60):
            p1 = Vector((tx, sy * 9.25, 12.90))
            p2 = Vector((tx, sy * 12.80, 8.90))
            mid = 0.5 * (p1 + p2)
            diff = p2 - p1
            pitch = math.atan2(diff.z, abs(diff.y))
            sub = bmesh.new()
            bmesh.ops.create_cube(sub, size=1.0)
            bmesh.ops.scale(sub, vec=Vector((0.22, diff.length, 0.22)), verts=sub.verts)
            xf = Matrix.Translation(mid) @ Matrix.Rotation(sy * pitch, 4, "X")
            _merge_sub(bm_marq, sub, xf)
    _finalize_bm("EntryM_BrushedAcousticBronze", bm_emb, m_bronze)
    _finalize_bm("EntryM_PatinatedCopperShell", bm_emc, m_copper)
    _finalize_bm("Marque_BrushedAcousticBronze", bm_marq, m_bronze)

    # 12. ShaftGlassCore & 13. ShaftBronzeSpine
    bm_sgc = bmesh.new()
    _add_cyl(bm_sgc, (0.0, 0.0, 42.20), 8.13, 8.13, 41.20, segs=32)
    _finalize_bm("ShaftGlassCore", bm_sgc, m_glass, smooth=True)

    bm_sbs = bmesh.new()
    for k in range(12):
        ang = k * (2.0 * math.pi / 12.0)
        _add_box(bm_sbs, (math.cos(ang) * 8.65, math.sin(ang) * 8.65, 42.10), (0.65, 0.44, 40.40), rot_z=ang, bevel=0.03)
    _finalize_bm("ShaftBronzeSpine", bm_sbs, m_bronze)

    # 14. Copper_PatinatedCopperShell (3 scalloped undulating tiers)
    bm_cop = bmesh.new()
    _add_scalloped_shell_tier(bm_cop, 22.40, 34.80, 8.60, 9.65, 8.05, segs=60, rings_z=8)
    _add_scalloped_shell_tier(bm_cop, 35.80, 48.20, 8.50, 9.55, 8.05, segs=60, rings_z=8)
    _add_scalloped_shell_tier(bm_cop, 49.20, 61.60, 8.35, 9.40, 8.05, segs=60, rings_z=8)
    _finalize_bm("Copper_PatinatedCopperShell", bm_cop, m_copper, smooth=True)

    # 15. Louvre_BlackenedSteelFrame & 16. Louvre_BrushedAcousticBronze (4 multi-ring collars)
    bm_ls = bmesh.new()
    bm_lb = bmesh.new()
    for z_collar, r_max in ((21.95, 10.658), (35.30, 10.20), (48.70, 9.95), (62.10, 9.65)):
        _add_ring_annulus(bm_ls, 7.82, r_max - 1.35, z_collar - 0.77, z_collar + 0.77, steps=32)
        for ring_off in (-0.54, -0.18, 0.18, 0.54):
            _add_ring_annulus(bm_lb, 7.90, r_max - abs(ring_off) * 0.45, z_collar + ring_off - 0.10, z_collar + ring_off + 0.10, steps=36)
    _finalize_bm("Louvre_BlackenedSteelFrame", bm_ls, m_steel, smooth=True)
    _finalize_bm("Louvre_BrushedAcousticBronze", bm_lb, m_bronze, smooth=True)

    # 17. CrownWarmGlow, 18. CrownS_BlackenedSteelFrame, 19. CrownAcousticDome (asymmetric offset +0.55, +0.55)
    c_off = (0.55, 0.55)
    bm_cwg = bmesh.new()
    _add_lathe(bm_cwg, [(6.14, 62.10), (6.14, 76.30)], steps=32, center_xy=c_off)
    _finalize_bm("CrownWarmGlow", bm_cwg, m_amber, smooth=True)

    bm_cs = bmesh.new()
    for k in range(16):
        ang = k * (2.0 * math.pi / 16.0)
        _add_box(bm_cs, (c_off[0] + math.cos(ang) * 6.32, c_off[1] + math.sin(ang) * 6.32, 69.40), (0.28, 0.22, 13.80), rot_z=ang)
    for zr in (63.5, 67.5, 71.5, 75.8):
        for k in range(16):
            ang = (k + 0.5) * (2.0 * math.pi / 16.0)
            _add_box(bm_cs, (c_off[0] + math.cos(ang) * 6.32, c_off[1] + math.sin(ang) * 6.32, zr), (0.20, 2.55, 0.24), rot_z=ang)
    _finalize_bm("CrownS_BlackenedSteelFrame", bm_cs, m_steel)

    bm_cdome = bmesh.new()
    dome_prof = []
    for i in range(9):
        phi = (i / 8.0) * (math.pi * 0.46)
        dome_prof.append((6.55 * math.cos(phi), 75.80 + 6.65 * math.sin(phi)))
    _add_lathe(bm_cdome, dome_prof, steps=32, center_xy=c_off)
    _finalize_bm("CrownAcousticDome", bm_cdome, m_bronze, smooth=True)

    # 20. SoaringCopperCrown, 21. CrownBronzeInnerLiners, 22. CrownR_BrushedAcousticBronze
    bm_scc = bmesh.new()
    _add_crown_shell(bm_scc, 61.80, 7.80, 0.52, segs=56, rings_z=12)
    _finalize_bm("SoaringCopperCrown", bm_scc, m_copper, smooth=True)

    bm_cbi = bmesh.new()
    _add_crown_shell(bm_cbi, 62.10, 7.28, 0.35, segs=48, rings_z=10)
    _finalize_bm("CrownBronzeInnerLiners", bm_cbi, m_bronze, smooth=True)

    details()

def finishes():
    finish('basalt','BasaltConcertPlaza','4a515b',.687,.019,'tuff',4.913,82)
    finish('bronze','BrushedAcousticBronze','b97732',.283,.691,'bronze',2.573,82,.065)
    finish('steel','BlackenedSteelFrame','352f38',.336,.741,'bronze',3.421,76)
    finish('stone','TravertinePiers','e6d4b7',.699,.041,'marble',4.581,85)
    finish('copper','PatinatedCopperShell','207970',.358,.487,'verdigris',6.575,148,.209)
    finish('amber','RecitalAmberGlow','ffaa59',.21,.145,'glass',3.589,76,.357,(1.,.353,.077,.982))
    finish('glass','ConcertSmokedGlass','23394b',.183,.362,'glass',3.021,76,.524)
    finish('brass','Pipework','e9c277',.269,.732,'bronze',2.114,71)


def details():
    group('Travertine stair flights')
    stair=[(-14.415,.0),(-10.659,.0),(-10.659,3.535)]
    for j in range(17,-1,-1):
        front=-14.415+.206*j
        stair.append((front,3.535*(j+1)/18))
        if j>0:
            stair.append((front,3.535*j/18))
    sheet('basalt',stair,-4.42,8.84)
    for j in range(18):
        front=-14.415+.206*j
        z=3.535*(j+1)/18
        block('bronze',front+.041,0,z-.063,.119,8.633,.076)
        for side in (-1,1):
            block('stone',front+.119,side*4.101,z-.132,.244,.576,.191)
    for s in (-1,1):
        for i in range(3):
            block('bronze',-14+i*1.341,s*4.3,.136,.094,.094,1.256+i*1.29)
        rod('brass',(-14.237,s*4.3,1.157),(-10.612,s*4.3,4.66),.089,6)
    place([(0.,0.,0.,j*pi/2) for j in range(4)])

    group('Double doors with starburst knobs')
    for s in (-1,1):
        x=s*2.438
        block('steel',x,-9.564,3.482,3.572,1.53,4.315)
        block('glass',x,-10.345,3.663,3.207,.177,3.276)
        block('amber',x,-10.347,7.095,3.154,.138,.524)
        for xx in (x-1.562,x,x+1.562):
            block('brass',xx,-10.462,3.513,.115,.145,4.27)
        for h in (3.691,6.843,7.548):
            block('bronze',x,-10.536,h,3.411,.177,.158)
        for k in (-1,1):
            block('brass',x+.231*k,-10.49,4.572,.078,.215,1.23)
        for j in range(8):
            a=j*pi/4
            rod('brass',(x+.323*cos(a),-10.439,5.241+.323*sin(a)),
                (x+.993*cos(a),-10.439,5.242+.993*sin(a)),.041,4)
    block('amber',0,-13.235,8.671,9.914,.123,.232)
    # A stringed lyre above the projecting marquee.
    for s in (-1,1):
        sweep('brass',[(s*x,-13.171,z) for x,z in ((.21,9.061),(.99,9.766),(1.13,10.54),
            (1.017,11.283),(.786,11.815),(.729,12.31),(1.067,12.741),(1.339,12.579))],.137,6)
        block('bronze',s*.71,-13.172,9.021,.208,.213,.813)
    block('brass',0,-13.181,11.855,1.679,.171,.162)
    for j in range(-2,3):
        block('brass',j*.241,-13.181,9.036+abs(j)*.105,.054,.081,2.893-abs(j)*.105)
    place([(0.,0.,0.,a) for a in (0.,pi)])

    # A row of unequal pipes follows each scallop, echoing the string lengths
    # of the lyre below. The ruled copper surfaces stay visible between pipes.
    group('Tuned ranks of three bowed acoustic pipes')
    for i,(z0,r0) in enumerate(((22.4,8.6),(35.8,8.5),(49.2,8.35))):
        for j in (-1,0,1):
            a=j*.061
            path=[]
            for k in range(9):
                v=k/8*(1.-abs(j)*.178)+.089*abs(j)
                bulge=sin(pi*v)
                scallop=.55*abs(sin(6*a))+.14*sin(24*a)
                r=r0+1.05*bulge+scallop*(.45+.55*bulge)+.07
                path.append((r*sin(a),-r*cos(a),z0+12.4*v))
            sweep('brass' if j==0 else 'bronze',path,.149 if j==0 else .122,6)
            x,y,z=path[0]
            drum('amber',x,y,z-.028,.171,.586,6)
            x,y,z=path[-1]
            drum('brass',x,y,z-.386,.201,.541,6)
    place([(0.,0.,0.,j*pi/6) for j in range(12)])
    group('Crown ribs follow the rising flare')
    for j in range(12):
        a=j*pi/6
        peak=.5+.5*cos(a-pi*.25)
        top=74.2+10.6*peak**1.35
        path=[]
        for i in range(8):
            v=i/7
            r=7.953+.65*v**1.4+3.05*v**1.6*peak
            path.append((r*cos(a),r*sin(a),61.8+(top-61.8)*v))
        sweep('bronze',path,.267,6)
    place()
    group('Gilt seam ribs on the concert dome')
    path=[(0,-6.569*cos(i*pi*.0575),75.791+6.661*sin(i*pi*.0575)) for i in range(9)]
    sweep('brass',path,.091,5)
    place([(.55,.55,0.,j*pi/8) for j in range(16)])


if __name__ == "__main__":
    build()
