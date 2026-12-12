"""
The Celestial Zenith Tower. A self-contained Blender study in metres.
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
    joints = kind in ('block', 'brick', 'faience', 'english')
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
    channels = nt.nodes.new('ShaderNodeSeparateColor')
    nt.links.new(image('surface', orm), channels.inputs[0])
    nt.links.new(channels.outputs[1], bs.inputs['Roughness'])
    nt.links.new(channels.outputs[2], bs.inputs['Metallic'])
    if kind != 'glass':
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


def setbacks(x, y, sections):
    """Stacked cornice profiles share joints and never hide floors inside a wall."""
    rings = [rect(x,y,z,w,d,c) for mat,z,w,d,c in sections]
    for a,b,section in zip(rings,rings[1:],sections):
        loft(section[0],[a,b],close=False)
    add(sections[0][0],rings[0],[tuple(reversed(range(len(rings[0]))))])
    add(sections[-1][0],rings[-1],[tuple(range(len(rings[-1])))])


def profiled_track(key,rings):
    """Sweep a polygon with smooth curvature but sharply folded long edges."""
    for i in range(len(rings[0])):
        pts,uv=[],[]
        total=0.
        for row in rings:
            a,b=row[i-1],row[i]
            if pts:
                total+=(Vector(pts[-2])-Vector(a)).length
            uv.extend(((0.,total),((Vector(a)-Vector(b)).length,total)))
            pts.extend((a,b))
        faces=[(j,j+1,j+3,j+2) for j in range(0,len(pts)-2,2)]
        add(key,pts,faces,len(faces),[tuple(uv[k] for k in f) for f in faces])
    n=len(rings[0])
    add(key,rings[0],[tuple(reversed(range(n)))])
    add(key,rings[-1],[tuple(range(n))])


# Two shuttered observatories crown the fluted colonnade. Four parabolas sweep toward a recessed glass gallery above a suspended, double-faced compass rose in brass and midnight enamel.


def finishes():
    finish('tile','Polished lapis and gilded veins','1b3551',.28,.14,'lapis',1.83,128,.27)
    finish('stone','Honey travertine','cda873',.68,.017,'block',4.1,144)
    finish('ivory','Carved oyster limestone','dfcfb2',.57,.008,'stone',3.4,96)
    finish('brass','Astronomical brass','c18d43',.246,.83,'bronze',1.85,114)
    finish('copper','Sea-green copper panels','2d6967',.424,.648,'verdigris',7.4,144)
    finish('iron','Blued structural steel','24313d',.46,.59,'bronze',2.3,88)
    finish('sky','Cobalt meridian glass','285b72',.207,.57,'glass',2.68,86,.61)
    finish('light','Honeysuckle opal glass','e4b96d',.36,.16,'glass',1.79,88,.28,(1.,.484,.118,.74))


def compass():
    return [(0.,0.,0.,i*pi/2) for i in range(4)]


def twins():
    return [(-7.492,0.,0.,-.264),(7.492,0.,0.,.326)]


def podium():
    group('01 • Lapis stylobate and moulded entablature')
    sections=[('tile',0.,28.1,28.1,2.5)]
    for i in range(8):
        w=28.1-.52*i
        sections.extend([('tile',.174*i+.139,w,w,2.5-.18*i),
                         ('ivory',.174*i+.174,w-.061,w-.061,2.5-.18*i)])
        if i<7:
            sections.append(('tile',.174*(i+1),w-.52,w-.52,2.5-.18*(i+1)))
    setbacks(0,0,sections)
    block('stone',0,0,1.382,16.08,16.08,5.93,.94)
    setbacks(0,0,[
        ('ivory',7.27,22.99,22.99,1.143),('brass',7.496,23.415,23.415,1.25),
        ('tile',7.596,23.415,23.415,1.25),('tile',7.599,23.19,23.19,1.19),
        ('ivory',8.48,23.191,23.191,1.19),('ivory',8.604,23.819,23.819,1.332),
        ('copper',8.793,23.819,23.819,1.332),('brass',8.946,24.219,24.219,1.416),
        ('copper',9.038,24.219,24.219,1.416),('tile',9.181,23.924,23.924,1.31)])
    place()

    group('02 • Fluted columns with paired bronze collars')
    block('tile',0,0,1.383,1.344,1.344,.296,.17)
    turn('ivory',0,0,[(.621,1.609),(.63,1.816),(.467,1.996),(.46,2.094)],12)
    # Twenty-four ridges on the shaft. Broad upper and lower collars pick up the light.
    loft('ivory',[[(r*(1-.091*(j%2))*cos(j*pi/24),r*(1-.091*(j%2))*sin(j*pi/24),z)
                   for j in range(48)] for z,r in ((2.04,.464),(6.603,.394))])
    turn('ivory',0,0,[(.391,6.516),(.474,6.79),(.66,7.041),(.689,7.211)],12)
    for r,z in ((.483,2.049),(.449,6.445),(.58,6.926)):
        drum('brass',0,0,z,r,.119,12)
    block('ivory',0,0,7.131,1.382,1.382,.237,.133)
    poses=[]
    for i in range(4):
        a=pi*i/2
        for j in range(5):
            x=-10.649+4.26*j
            poses.append((x*cos(a)+10.649*sin(a),x*sin(a)-10.649*cos(a),0,a))
    place(poses)


def flower(key,x,y,z,r):
    # Folded four-point metal star.
    pts=[(x,y-.189*r,z)]
    for i in range(8):
        a=i*pi/4
        d=r*(1 if i%2==0 else .288)
        pts.append((x+d*cos(a),y,z+d*sin(a)))
    add(key,pts,[(0,i+1,(i+1)%8+1) for i in range(8)])


def entrance():
    group('03 • Meridian doors and bronze fanlights')
    for j in (-1,0,1):
        x=4.27*j
        block('tile',x,-8.05,1.39,3.55,.277,3.832)
        block('sky',x,-8.196,1.411,2.851,.165,3.774)
        for u in (-1,0,1):
            block('brass',x+1.406*u,-8.298,1.391,.153,.16,3.799)
        for z in (1.41,4.609,5.018):
            block('brass',x,-8.293,z,2.921,.161,.105)
        for s in (-1,1):
            block('brass',x+.229*s,-8.349,2.4,.071,.196,1.128)
        # A true lunette, cut through by radial glazing bars.
        sheet('light',[(x+1.462*cos(i*pi/12),5.075+1.454*sin(i*pi/12))
                       for i in range(13)],-8.189,.251)
        arch('brass',x,-8.335,5.088,1.437,1.423,.156,.398,14)
        arch('ivory',x,-8.226,5.088,1.616,1.606,.245,.53,14)
        for j in range(7):
            a=pi*j/6
            rod('iron',(x,-8.247,5.084),(x+1.467*cos(a),-8.247,5.084+1.44*sin(a)),.055,4)
    place(compass())

    group('04 • Night-sky frieze')
    for j in range(22):
        x=(j-10.5)*.936
        flower('brass' if j%2==0 else 'light',x,-11.589,8.027,.33 if j%2==0 else .216)
    for z in (7.713,8.347):
        block('brass',0,-11.609,z,20.871,.108,.062)
    place(compass())


def shafts():
    group('05 • Paired meridian shafts')
    turn('stone',0,0,[(4.485,9.064),(4.315,10.456),(3.844,11.741),(3.669,13.281)],24)
    turn('sky',0,0,[(3.581,13.206),(3.214,33.694),(3.337,47.524),(3.723,51.563)],20)
    for z,r in ((10.22,4.47),(12.98,3.759),(22.442,3.54),(32.66,3.405),
                (46.973,3.429),(51.411,3.804)):
        turn('tile',0,0,[(r-.123,z-.16),(r+.112,z+.08),
                          (r+.112,z+.513),(r-.099,z+.642)],20)
        drum('brass',0,0,z+.133,r+.179,.132,20)
    for z in (16.336,19.348,25.914,29.198,35.736,38.901,42.244):
        r=3.614-.019*(min(z,33)-13)+.009*max(0.,z-33.)
        drum('brass',0,0,z,r,.092,20)
    place(twins())

    group('06 • Carved, tapering stone fins')
    loft('ivory',[rect(0,-r,z,w,d) for z,r,w,d in
                  ((9.049,4.19,1.222,.99),(13.237,3.739,.917,.873),
                   (24.48,3.439,.568,.657),(34.098,3.297,.51,.583),
                   (46.916,3.409,.629,.665),(51.62,3.898,.962,1.12),(52.511,4.198,1.332,1.317))])
    loft('brass',[rect(0,-r,z,w,.135) for z,r,w in
                  ((10.154,4.545,.234),(13.278,4.167,.261),(24.538,3.744,.173),
                   (34.098,3.572,.137),(46.916,3.733,.161),(51.55,4.467,.23),(52.506,4.81,.31))])
    loft('light',[rect(0,-r,z,w,.125) for z,r,w in
                  ((9.344,4.73,.05),(10.714,4.651,.436),(13.271,4.242,.281),
                   (16.334,4.131,.036))])
    block('brass',0,-4.606,10.249,1.115,.384,.227)
    block('brass',0,-4.038,51.551,1.081,1.227,.224,.082)
    block('ivory',0,-4.221,52.42,1.4,1.418,.296,.117)
    poses=[(x,y,z,a+j*tau/10) for x,y,z,a in twins() for j in range(10)]
    place(poses)


def flying_arch(side):
    # A quadratic in elevation. The thrust of each pair lands at the four piers.
    name='07 • Side' if side else '08 • Processional'
    group(name+' parabolic buttress')
    n=46
    span=10.336
    rise=42.862 if side else 36.563
    base=10.368
    curve=[]
    for j in range(n+1):
        t=2*j/n-1.
        u=.41*t+.59*t*t*t
        h=1.-u*u
        d=sqrt(span**2+4*rise*rise*u*u)
        dx,dz=2*rise*u/d,span/d
        y=-10.565+h*(3.166 if side else 7.205)
        curve.append((span*u,y,base+rise*h,dx,dz,.686+.571*u*u))

    def mould(key,face,offset,thickness,width,trim):
        rings=[]
        for x,y,z,dx,dz,w in curve:
            p=width*w*.5
            t=thickness*.5
            c=min(trim,p*.69,t*.82)
            profile=[(-t,-p),(t,-p),(t,p),(-t,p)] if not c else [
                (-t+c,-p),(t-c,-p),(t,-p+c),(t,p-c),
                (t-c,p),(-t+c,p),(-t,p-c),(-t,-p+c)]
            rings.append([(x+dx*(o+offset*w),y+k+face,z+dz*(o+offset*w)) for k,o in profile])
        profiled_track(key,rings)
    mould('ivory',0.,0.,1.498,1.795,.164)
    mould('tile',-.781,0.,.183,1.02,.05)
    for s in (-1,1):
        mould('brass',-.816,s*.557,.139,.122,0)
    mould('copper',-.131,.888,1.397,.192,.046)
    # The reveal runs from each pier to the crown.
    mould('light',-.909,0.,.117,.116,0)
    if not side:
        y=curve[n//2][1]
        z=curve[n//2][2]
        rod('brass',(0,y-1.136,z),(0,y-.469,z),.834,20)
        rod('tile',(0,y-1.213,z),(0,y-1.048,z),.681,20)
        flower('light',0,y-1.21,z,.628)
    for j in (1,3,6,10,15,19,23,27,31,36,40,43,45):
        # Bronze rolls close each seam on the curved copper flashing.
        x,y,z,dx,dz,w=curve[j]
        rod('brass',(x+.98*dx*w,y-.83,z+.98*dz*w),
            (x+.98*dx*w,y+.58,z+.98*dz*w),.068,6)
    place([(0,0,0,(side+2*i)*pi/2) for i in range(2)])

    group(name+' pier and cast capitals')
    x,y=-10.53,-10.53
    block('stone',x,y,9.069,2.482,2.451,1.017,.31)
    block('brass',x,y,10.039,2.651,2.651,.187,.339)
    block('ivory',x,y,10.18,2.486,2.514,.399,.319)
    place([(0,0,0,(side+2*i)*pi/2) for i in range(2)])


def meridian():
    group('09 • Bridge of meridian glass')
    setbacks(0,0,[('iron',38.844,12.312,4.392,.938),('brass',39.283,12.897,5.397,.723),
                  ('tile',39.458,13.084,5.947,.971),('ivory',40.018,13.122,5.947,.971),
                  ('brass',40.354,13.489,6.267,.932),('copper',40.481,13.528,6.379,.96)])
    block('sky',0,0,40.423,11.475,5.181,5.954,.316)
    setbacks(0,0,[('brass',46.329,13.91,6.379,.953),('ivory',46.488,13.73,6.241,.867),
                  ('tile',46.984,13.623,5.892,.809),('copper',47.284,13.378,5.319,.871),
                  ('copper',47.774,12.927,4.129,.879)])
    place()

    group('10 • Recessed bays and balconettes')
    for z in (40.807,42.334,44.195,45.763):
        block('iron',0,-2.655,z,8.142,.181,.165)
    for j in range(11):
        x=(j-5)*.811
        block('brass',x,-2.716,40.379,.132,.222,6.054)
        if j in (1,4,6,9):
            block('light',x,-2.831,42.471,.111,.083,1.697)
    block('brass',0,-3.038,41.52,8.6,.149,.124)
    for i in range(19):
        block('iron',(i-9)*.448,-3.038,40.475,.083,.101,1.075)
    place([(0,0,0,0),(0,0,0,pi)])


def rose():
    group('11 • Suspension and spindle')
    turn('brass',0,0,[(.051,20.689),(.276,21.691),(.234,24.317),
                      (.568,25.467),(.541,25.869),(.188,26.567),
                      (.188,32.188),(.618,32.567),(.681,33.019),(.307,33.341),
                      (.332,36.684),(.793,38.12),(1.359,38.522),(1.396,39.382)],16)
    turn('tile',0,0,[(.187,33.032),(.42,33.471),(.42,35.299),
                     (.507,35.472),(.255,36.336)],14)
    for s in (-1,1):
        sweep('brass',[(1.825*s,0,39.428),(1.576*s,0,36.691),
                       (1.083*s,0,34.151),(.193*s,0,31.673)],.122,6)
    place()

    group('12 • Double-sided astrolabe and graduated brass scale')
    z0=29.041
    arch('brass',0,-.283,z0,3.068,3.068,.248,.571,48,0,tau)
    arch('tile',0,-.316,z0,2.816,2.816,.294,.629,48,0,tau)
    arch('brass',0,-.252,z0,2.677,2.677,.178,.51,48,0,tau)
    for j in range(48):
        r=2.809 if j%3==0 else 2.931
        a=tau*j/48
        arch('brass',0,-.349,z0,r,r,3.093-r,.709,1,a-.015,a+.015)
    # Radial folds catch different highlights across the two faces.
    stars=[(0.,-.719,z0),(0.,.719,z0)]
    for i in range(32):
        a=i*pi/16
        r=(2.795 if i%8==0 else (2.27 if i%4==0 else (1.591 if i%2==0 else .851)))
        stars.append((r*cos(a),0.,z0+r*sin(a)))
    for j in range(32):
        i,k=j+2,(j+1)%32+2
        mat='brass' if j%2==0 else 'light'
        add(mat,[stars[m] for m in (0,i,k,1)],[(0,1,2),(3,2,1)])
    rod('brass',(0,-.729,z0),(0,.729,z0),.532,20)
    rod('sky',(0,-.839,z0),(0,.839,z0),.354,20)
    place()


def upper():
    group('13 • Cantilevered drum and upper court')
    turn('ivory',0,0,[(3.475,50.88),(3.904,51.571),(4.331,52.075),(5.127,52.691),
                       (5.698,52.842),(5.882,53.178),(5.882,53.511)],24)
    turn('copper',0,0,[(5.602,53.351),(5.996,53.441),(6.022,53.686),
                        (5.852,53.853),(5.824,54.055)],24)
    drum('brass',0,0,53.527,6.047,.116,24)
    drum('sky',0,0,53.979,4.521,3.927,24)
    turn('ivory',0,0,[(4.524,57.637),(4.941,57.796),(5.142,58.169),(5.137,58.391)],24)
    turn('copper',0,0,[(5.029,58.236),(5.513,58.44),(5.621,58.687),
                        (5.463,59.054),(5.325,59.338),(5.351,59.614)],28)
    drum('brass',0,0,59.114,5.501,.18,28)
    drum('iron',0,0,59.515,5.39,.313,28)
    ring('brass',0,0,55.114,5.621,.087,28,5)
    ring('iron',0,0,54.447,5.62,.056,28,4)
    place(twins())

    group('14 • Open upper gallery railing and mullions')
    for j in range(24):
        a=j*pi/12
        x,y=cos(a),sin(a)
        block('brass',4.517*x,4.517*y,53.961,.237,.147,3.941,0.,a)
        block('iron',5.596*x,5.596*y,54.019,.096,.096,1.109,0.,a)
        if j%2==0:
            block('ivory',4.696*x,4.696*y,54.011,.471,.427,3.788,.083,a)
            block('light',4.928*x,4.928*y,54.574,.091,.168,1.571,0.,a)
    place(twins())


def roofs():
    # Two copper shutters sit on either side of the slot. Intersect the shell
    # with planes parallel to its slot to keep the tracks exactly parallel.
    group('15 • Twin copper hemispheres')
    r,h=5.201,59.704
    n=18

    def cap(x,a,offset=0.):
        d=sqrt(r*r-x*x)+offset
        return (x,-d*cos(a),h+d*sin(a))

    for s in (-1,1):
        cols=[s*x for x in (.719,1.627,2.438,3.173,3.896,4.456,4.871,5.093,5.196)]
        if s<0:
            cols.reverse()
        points=[cap(x,j*pi/n) for x in cols for j in range(n+1)]
        uv=[(x,pi*r*j/n) for x in cols for j in range(n+1)]
        faces=[]
        for i in range(len(cols)-1):
            for j in range(n):
                a=i*(n+1)+j
                faces.append((a,a+n+1,a+n+2,a+1))
        add('copper',points,faces,len(faces),[tuple(uv[i] for i in f) for f in faces])
        for d in (.72,2.442,3.904,4.861):
            sweep('brass' if d<1 else 'copper',[cap(s*d,j*pi/n,.023) for j in range(n+1)],
                  .122 if d<1 else .073,5)
        # A deep reveal on either edge of the black shutter.
        edge=[cap(s*.719,j*pi/n,p) for j in range(n+1) for p in (0.,-.591)]
        faces=[(i,i+2,i+3,i+1) for i in range(0,2*n,2)]
        add('iron',edge,faces if s>0 else [tuple(reversed(f)) for f in faces],n)
        # Outboard hubs cover the ends of the two shells.
        ends=[cap(s*5.196,j*pi/n) for j in range(n+1)]
        add('copper',ends,[tuple(range(n+1)) if s<0 else tuple(reversed(range(n+1)))])
        rod('brass',(s*5.081,0,h+.047),(s*5.287,0,h+.047),.413,14)
        rod('iron',(s*5.242,0,h+.047),(s*5.403,0,h+.047),.233,12)
    # A ribbed interior lid remains visible down the slot.
    dark=[cap(x,j*pi/n,-.53) for j in range(n+1) for x in (-.787,.787)]
    faces=[(i,i+1,i+3,i+2) for i in range(0,2*n,2)]
    add('iron',dark,faces,n)
    for j in range(0,n+1,3):
        rod('brass',cap(-.763,j*pi/n,-.49),cap(.763,j*pi/n,-.49),.065,5)
        for s in (-1,1):
            rod('brass',cap(s*1.072,j*pi/n,-.076),cap(s*1.072,j*pi/n,.079),.102,7)
    for j in range(48):
        a=tau*j/48.
        r=5.527
        block('brass',r*cos(a),r*sin(a),58.609,.167,.078,.408 if j%4==0 else .229,0.,a)
    place(twins())


def terrace():
    # A north-south line under the spindle, an azimuth scale and open guardrails.
    group('16 • Terrace of the meridian')
    block('brass',0,0,9.148,.107,21.778,.052)
    drum('copper',0,0,9.154,2.948,.061,36)
    ring('brass',0,0,9.214,2.924,.077,36,4)
    drum('tile',0,0,9.202,2.576,.035,36)
    ring('brass',0,0,9.228,2.5,.049,36,4)
    for i in range(32):
        a,b,c=i*tau/32,(i+.5)*tau/32,(i+1)*tau/32
        r=2.403 if i%4==0 else 1.771
        add('ivory' if not i%2 else 'brass',
            [(0,0,9.291),(r*cos(a),r*sin(a),9.236),(.948*cos(b),.948*sin(b),9.236)],[(0,1,2)])
        add('brass',[(0,0,9.291),(.948*cos(b),.948*sin(b),9.236),
            ((2.403 if (i+1)%4==0 else 1.771)*cos(c),(2.403 if (i+1)%4==0 else 1.771)*sin(c),9.236)],[(0,1,2)])
    place()

    group('17 • Guardrail, glazed markers and return')
    for z in (9.491,10.254):
        block('brass',0,-11.134,z,19.192,.106,.083)
    for j in range(21):
        x=(j-10)*.946
        block('iron',x,-11.133,9.136,.076,.103,1.177)
        if j%5==0:
            block('copper',x,-11.133,9.15,.27,.283,1.276,.057)
            turn('light',x,-11.133,[(.107,10.397),(.17,10.559),(.083,10.841)],8)
            drum('brass',x,-11.133,10.816,.127,.076,8)
    place(compass())


def build():
    prepare()
    finishes()
    podium()
    entrance()
    shafts()
    flying_arch(0)
    flying_arch(1)
    meridian()
    rose()
    upper()
    roofs()
    terrace()


if __name__ == "__main__":
    build()
