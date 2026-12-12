"""
The Tidal Gauge House. Blender kit refinement.
Original public model SHA-256 b90b8e1ee764fd719a6c0076e8dd0127c7808db22c5a81384d0a811ba3524b2b.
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

# Dimensions recovered from the public embedded glTF. The original slot had no
# editable recipe. The shaft and string courses are measured at the corners.
def build():
    prepare()
    finish('basalt','Dark basalt','384452',.641,.051,'tuff',4.113,128)
    finish('stone','Weathered limestone','dbcea6',.703,.028,'block',3.74,147)
    finish('bronze','Aged bronze','925329',.351,.714,'bronze',2.04,108,.08)
    finish('oak','Oiled oak','824225',.422,.04,'timber',1.951,114)
    finish('glass','Dark harbour glass','144560',.191,.346,'glass',3.638,92,.518)
    finish('copper','Patinated copper','297870',.385,.467,'verdigris',4.762,139,.216)
    finish('ivory','Ivory enamel','ffe5a9',.257,.094,'glass',2.412,86,.265,(1.,.56,.171,.382))
    finish('red','Vermilion bunting','b73623',.657,.019,'canvas',1.517,103)

    group('Breakwater and tapering gauge shaft')
    turn('basalt',0,0,[(12.6,0.),(12.4,.35),(11.6,.9),(10.4,1.5),(9.6,2.2),(9.4,2.6),(9.4,2.8)],40)
    turn('stone',0,0,[(7.2,2.6),(7.2,3.4),(7.4,3.5),(7.4,3.9),(6.9,4.1)],8,pi/8,False)
    turn('stone',0,0,[(6.9,4.),(6.2,23.)],8,pi/8,False)
    for r,z in ((6.784,8.25),(6.60,13.25),(6.416,18.25),(6.25,22.75)):
        turn('stone',0,0,[(r,z),(r+.3,z+.15),(r+.3,z+.4),(r,z+.55)],8,pi/8,False)
    turn('basalt',0,0,[(6.3,23.269),(7.6,24.3),(7.6,24.7)],24,smooth=False)
    place()

    # Model a staff gauge on the front of the stone face. Raise high-water
    # marks past the string courses and clear the entrance below low water.
    group('Recessed enamel tide staff')
    block('basalt',0,-6.328,8.458,2.015,1.098,9.817,.103)
    block('bronze',0,-6.817,8.531,1.743,.173,9.716)
    block('glass',0,-6.912,8.648,1.489,.102,9.482)
    for k in range(33):
        z=8.995+.273*k
        w=.411 if k%2 else (.791 if k%4==0 else .613)
        block('ivory',-.698+.5*w,-6.989,z,w,.117,.102 if k%4==0 else .067)
    for s in (-1,1):
        block('bronze',.807*s,-6.984,8.597,.161,.211,9.549)
    # The digits are enamel strokes, never text or external font objects.
    lines=((.0,.23,.27,.052),(.12,.115,.043,.23),(.12,-.115,.043,.23),
           (.0,-.23,.27,.052),(-.12,-.115,.043,.23),(-.12,.115,.043,.23),(.0,.0,.27,.052))
    for k,digit in enumerate(('012345','12','01643','01623','5612','05623','056423','012','0123456')):
        for idx in digit:
            x,z,w,h=lines[int(idx)]
            block('ivory',.46+x,-6.99,9.048+1.092*k+z-h*.5,w,.089,h)
    # Needle and the two float guides.
    sheet('red',[(-.864,12.165),(-.127,12.47),(-.864,12.763)],-7.192,.279)
    rod('bronze',(0,-5.637,20.663),(0,-6.438,20.663),1.508,24)
    rod('glass',(0,-6.353,20.663),(0,-6.538,20.663),1.317,24)
    for k in range(12):
        a=k*pi/6
        rod('ivory',(1.001*sin(a),-6.549,20.663+1.001*cos(a)),
            (1.231*sin(a),-6.549,20.663+1.231*cos(a)),.057,4)
    rod('red',(-.341,-6.581,20.448),(.876,-6.581,21.235),.089,5)
    rod('bronze',(0,-6.459,20.663),(0,-6.721,20.663),.168,8)
    place()

    group('Oak landing doors beneath a stone arch')
    for s in (-1,1):
        block('stone',s*2.301,-6.49,2.63,.604,1.458,3.411)
        block('stone',s*3.201,-6.832,2.627,.887,1.424,3.741,.106)
        block('oak',s*1.004,-6.896,2.717,1.965,.493,3.303,.071)
        for z in (3.27,5.315):
            block('bronze',s*1.162,-7.167,z,1.72,.149,.157)
        rod('bronze',(s*.243,-7.13,4.192),(s*.243,-7.298,4.192),.141,8)
        rod('glass',(s*1.109,-7.085,4.434),(s*1.109,-7.277,4.434),.46,12)
        arch('bronze',s*1.109,-7.326,4.434,.429,.429,.124,.253,12,0.,tau)
        drum('bronze',s*3.201,-6.832,6.311,.412,.293,8)
        drum('ivory',s*3.201,-6.832,6.553,.313,.698,8)
        turn('copper',s*3.201,-6.832,[(.464,7.211),(.457,7.297),(.074,7.827)],8)
    arch('stone',0,-7.216,6.,2.,2.,.6,1.417,18)
    sheet('ivory',[(2.017*cos(j*pi/16),6.+2.013*sin(j*pi/16)) for j in range(17)],-6.959,.572)
    for k in range(1,8):
        rod('bronze',(0,-7.012,6.0),(2.021*cos(k*pi/8),-7.012,6.+2.021*sin(k*pi/8)),.078,4)
    block('bronze',0,-7.06,5.961,4.25,.28,.139)
    place()
    group('Quay apron and cast mooring posts')
    step=[(-13.987,0.),(-8.124,0.),(-8.124,2.847),(-10.473,2.847)]
    for j in range(13,-1,-1):
        x=-13.987+.251*j
        step.append((x,2.847*(j+1)/14))
        if j:step.append((x,2.847*j/14))
    sheet('basalt',step,-2.85,5.70)
    for s in (-1,1):
        for y in (-9.896,-7.888):
            turn('bronze',y,2.391*s,[(.321,2.746),(.321,3.011),(.214,3.085),(.207,3.734),(.371,3.824),(.336,3.983)],8)
        sweep('bronze',[(-9.896+.251*j,2.391*s,3.523-.522*sin(j*pi/8)) for j in range(9)],.048,5)
    place([(0.,0.,0.,pi/2)])

    group('Arched harbour windows')
    for z,r in ((10.,6.18),(15.,6.01),(19.8,5.848)):
        y=-r-.127
        block('glass',0,-r,z,.942,.294,1.831)
        sheet('glass',[(.475*cos(j*pi/7),z+1.733+.47*sin(j*pi/7)) for j in range(8)],y,.29)
        arch('bronze',0,y-.064,z+1.747,.46,.46,.169,.263,7)
        for s in (-1,1):
            block('stone',.548*s,y+.014,z,.191,.321,1.783)
        block('stone',0,y-.058,z-.138,1.389,.441,.199)
        block('bronze',0,y-.073,z+.853,1.126,.11,.077)
    array([(0.,0.,0.,j*pi/4) for j in range(1,8)])
    place()

    group('Glazed signal room and watch gallery')
    drum('stone',0,0,24.657,5.2,.643,12,smooth=False)
    drum('glass',0,0,25.277,4.9,3.747,12,smooth=False)
    turn('stone',0,0,[(5.,28.979),(5.6,29.4),(5.6,29.7),(5.1,29.8)],24,smooth=False)
    for j in range(24):
        a=j*pi/12
        drum('bronze',7.3*cos(a),7.3*sin(a),24.673,.066,1.171,5)
        if j%2==0:
            block('bronze',4.959*cos(a),4.959*sin(a),25.226,.212,.171,3.836,angle=a)
        else:
            block('bronze',4.756*cos(a),4.756*sin(a),27.813,.16,2.59,.141,angle=a)
            block('ivory',4.718*cos(a),4.718*sin(a),27.926,.118,2.279,.808,angle=a)
    for z in (25.321,25.831):
        ring('bronze',0,0,z,7.30,.066,24,4)
    place()
    group('Patinated dome and rolled standing seams')
    roof=[(5.1,29.8),(5.062,30.348),(4.944,30.887),(4.75,31.407),(4.482,31.9),
          (4.142,32.357),(3.734,32.77),(3.264,33.132),(2.734,33.437),(2.149,33.68),
          (1.512,33.857),(.817,33.964),(.35,34.)]
    turn('copper',0,0,roof,28)
    turn('bronze',0,0,[(.35,33.9),(.5,34.3),(.2,34.8),(.12,36.8),(.25,37.),(.061,37.4)],12)
    for j in range(8):
        a=j*pi/4
        sweep('bronze',[(r*cos(a),r*sin(a),z+.026) for r,z in roof[::2]],.077,5)
    place()
    group('Striped harbour pennant')
    for i in range(3):
        def row(x):
            t=x/4.305
            y=.358*sin(10*t)
            z=35.492+.111*cos(7*t)-.39*t
            h=1.137-.936*t
            return [(x,y-.031,z),(x,y+.031,z),(x,y+.031,z+h),(x,y-.031,z+h)]
        loft('ivory' if i==1 else 'red',[row(4.305*(j/15+i/3)) for j in range(6)])
    place()


    group('Rescue rings on the gallery rail')
    for s in (-1,1):
        x=3.70*s
        y=-6.481
        for k in range(8):
            a=k*pi/4
            arch('ivory' if k%2 else 'red',x,y-.129,25.367,.578,.578,.179,.234,4,a,a+pi/4)
        for t in (-1,1):
            rod('bronze',(x+t*.349,y-.023,25.91),(x+t*.349,y+.679,25.77),.057,5)
    place()
    group('Boat poles in the quay cleats')
    for s in (-1,1):
        for i in range(3):
            block('bronze',s*2.725,-13.731+1.43*i,.153+i*1.129,.104,.104,1.338)
        rod('bronze',(s*2.725,-13.826,1.383),(s*2.725,-10.357,4.208),.077,6)
    place()


if __name__ == "__main__":
    build()
