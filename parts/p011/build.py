"""
Five-Eave Timber Pagoda. A self-contained Blender study in metres.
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


def setbacks(x, y, sections):
    """Stacked cornice profiles share joints and never hide floors inside a wall."""
    rings = [rect(x,y,z,w,d,c) for mat,z,w,d,c in sections]
    for a,b,section in zip(rings,rings[1:],sections):
        loft(section[0],[a,b],close=False)
    add(sections[0][0],rings[0],[tuple(reversed(range(len(rings[0]))))])
    add(sections[-1][0],rings[-1],[tuple(range(len(rings[-1])))])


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


# Five hip roofs sweep upward into bronze bells. Vermilion columns, interlocking timber brackets and open balustrades rise from a hand-set granite terrace to a turned bronze finial.


def timber():
    finish('floor','Grey coursed foundation stone','887c70',.82,.01,'block',3.1,160)
    finish('red','Cinnabar lacquer on cedar','862e1d',.39,.04,'timber',1.65,120,.37)
    finish('ink','Carbon-black chestnut','33272a',.56,.03,'timber',1.54,96)
    finish('tiles','Glazed iron-black roof tile','293d47',.34,.17,'slate',2.2,156,.24)
    finish('gold','Bell metal and hammered bronze','bd8b4b',.26,.83,'bronze',1.5,112)
    finish('teal','Malachite mineral pigment','22685e',.61,.04,'timber',1.7,112)
    finish('paper','Waxed rice paper screen','bf9e72',.7,0.,'timber',1.8,72,0.,(.98,.51,.19,.29))
    finish('lamp','Amber ribbed lantern silk','cc5021',.48,.014,'timber',.51,96,0.,(.98,.21,.047,1.29))


def plinth():
    group('01 • Granite terrace and six mitred steps')
    levels=[('floor',0,25.18,25.18,.9)]
    for j in range(6):
        w=25.18-.61*j
        levels.extend([('floor',j*.175+.15,w,w,.9),
                       ('floor',j*.175+.175,w-.048,w-.048,.9)])
        if j<5:
            levels.append(('floor',j*.175+.175,w-.61,w-.61,.9))
    setbacks(0,0,levels)
    place()
    group('02 • Pierced terrace rail and vase posts')
    for s in (-1,1):
        for j in range(5):
            x=s*(2.93+j*1.86)
            if s>0 or j<4:
                loft('floor',[rect(x,-10.37,z,w,w) for z,w in
                              ((1.,.36),(2.09,.32),(2.15,.48),(2.27,.48),(2.36,.21))])
            if j<4:
                block('floor',x+s*.93,-10.37,1.31,1.82,.138,.48)
        for z in (1.16,1.88):
            block('floor',s*6.64,-10.37,z,7.38,.21,.19)
    place([(0,0,0,j*pi/2) for j in range(4)])


def screens(k,z,w,gallery):
    group('Timber storey %d • planked floor and heart post'% (k+1))
    if k:
        block('ink',0,0,z-.43,2*gallery,2*gallery,.38,.08)
        block('red',0,0,z-.11,2*gallery+.12,2*gallery+.12,.19,.08)
    block('ink',0,0,z-.032,w*2,w*2,4.66,.09)
    block('red',0,0,z+3.6,2*gallery,2*gallery,.29,.08)
    place()
    group('Timber storey %d • latticed screens and cinnabar double leaves'% (k+1))
    block('paper',0,-w-.033,.75,w*2-.34,.093,2.54)
    block('red',0,-w-.09,.045,w*2,.23,.84)
    for j in range(-5,6):
        u=j*w/5.24
        block('ink',u,-w-.121,.74,.105,.13,2.73)
    for h in (.89,2.37,2.94,3.29):
        block('ink',0,-w-.113,h,2*w,.132,.091)
    if not k:
        for s in (-1,1):
            block('red',s*1.03,-w-.24,.01,2.04,.137,3.34,.029)
            block('gold',s*.18,-w-.316,1.61,.2,.155,.36,.039)
            for h in (.41,2.93):
                block('ink',s*1.02,-w-.342,h,1.99,.111,.12)
            for j in range(4):
                # Bronze boss heads pick out both forged straps.
                for h in (.47,2.99):
                    rod('gold',(s*(.38+.44*j),-w-.337,h),(s*(.38+.44*j),-w-.432,h),.043,4)
            for a in (-1,1):
                block('ink',1.03*s+a*.69,-w-.33,.51,.071,.043,2.46)
    array([(0,0,z,j*pi/2) for j in range(4)])
    place()


def brackets(k,z,g):
    group('Timber storey %d • mortised galleries and interlocking brackets'% (k+1))
    for i in range(3):
        x=(2*i/3-1)*g
        turn('red',x,-g,[(.218,.219),(.254,.323),(.237,3.53)],8)
        drum('floor',x,-g,-.02,.329,.3,6,pi/6)
        # Stacked dougong blocks, set across the beam and then into the eave.
        loft('teal',[rect(x,-g,z,w,w) for z,w in ((3.33,.5),(3.67,.83))])
        block('red',x,-g-.37,3.62,.49,1.65,.21)
        block('gold',x,-g-.91,3.78,.51,.48,.21)
        block('teal',x,-g-.91,3.97,1.55,.43,.23)
    block('teal',0,-g-.03,3.04,2*g+.32,.38,.39)
    block('gold',0,-g-.23,3.13,2*g+.24,.064,.113)
    block('ink',0,-g-.96,4.09,2*g+1.97,.39,.34)
    if k:
        for j in range(8):
            x=(j/4-1)*(g+.53)
            block('red',x,-g-.53,.05,.132,.13,1.04)
        for height in (.36,1.01):
            block('red',0,-g-.53,height,2*g+1.24,.164,.112)
    poses=[(0,0,z,j*pi/2) for j in range(4)]
    if k%2==0:
        array(poses)
        place()
    else:
        place(poses)


def roof(k,z,w,g,rise):
    group('Roof %d • curved hip tiles and rolled eaves'% (k+1))
    outer=11.88-.985*k
    inner=w-.86 if k<4 else .24

    def point(u,t):
        span=outer+(inner-outer)*t
        corner=1.53*abs(u)**3.5*(1.-t)**2
        return (u*span,-span,4.36+(rise-4.42)*t**1.63+corner)

    m,n=10,4
    for mat,drop in (('tiles',0),('red',-.254)):
        points=[]
        faces=[]
        coords=[]
        for j in range(n+1):
            for i in range(m+1):
                x,y,h=point(2*i/m-1,j/n)
                points.append((x,y,h+drop))
                coords.append((x,y))
        for j in range(n):
            for i in range(m):
                a=j*(m+1)+i
                f=(a,a+1,a+m+2,a+m+1)
                faces.append(tuple(reversed(f)) if drop else f)
        add(mat,points,faces,len(faces),[tuple(coords[p] for p in face) for face in faces])
    for material,yoffset,ht,t in (('ink',0.,-.29,.32),('gold',-.02,-.114,.079)):
        pts=[]
        for i in range(m+1):
            x,y,h=point(2*i/m-1,0)
            pts.extend([(x,y+yoffset,h+ht),(x,y+yoffset,h+ht+t)])
        add(material,pts,[(2*i,2*i+2,2*i+3,2*i+1) for i in range(m)],m)

    # Raised glazed hip roll runs all the way to the curled tip.
    shots=[point(1,j/n) for j in range(n,-1,-1)]
    shots.extend([(outer+.34,-outer-.34,6.21),(outer+.45,-outer-.45,6.72)])
    sweep('tiles',shots,.17,7)
    # Broad tile battens run up the slope.
    for u in (-.8,-.4,0,.4,.8):
        pts=[]
        for j in range(n+1):
            x,y,h=point(u,j/n)
            pts.extend([(x-.088,y,h-.018),(x,y,h+.126),(x+.088,y,h-.018)])
        faces=[(i,i+1,i+4,i+3) for j in range(n) for i in (3*j,3*j+1)]
        add('tiles',pts,faces,len(faces))
        add('gold',pts[:3],[(2,1,0)])
    # A short chain and cast bell under each lifted corner.
    x=outer-.065
    drum('gold',x,-x,5.012,.041,.89,5)
    turn('gold',x,-x,[(.29,4.62),(.20,4.77),(.14,5.02),(.078,5.09)],8)
    place([(0,0,z,j*pi/2) for j in range(4)])

    group('Roof %d • central frame'% (k+1))
    if k==4:
        loft('ink',[rect(0,0,h,a*2,a*2,.11) for h,a in
                    [(z+4.38,w-.11),(z+rise+.048,inner+.079)]])
    else:
        # Spread the weight of each upper storey into the lower steel-shod rafters.
        gallery=w+1.0
        setbacks(0,0,[('red',z+4.38,w*2,w*2,.12),
                       ('teal',z+rise-1.02,2*gallery-.96,2*gallery-.96,.103),
                       ('gold',z+rise-.75,2*gallery-.49,2*gallery-.49,.16),
                       ('teal',z+rise-.68,2*gallery-.49,2*gallery-.49,.16),
                       ('red',z+rise-.41,2*gallery,2*gallery,.17)])
    place()


def peak(z):
    group('Top • turned bronze mast and nine tapering discs')
    turn('gold',0,0,[(.93,z-.42),(.91,z-.13),(.65,z+.15),(.56,z+.38),
                     (.81,z+.49),(.47,z+.69),(.29,z+1.03),(.164,z+4.49),
                     (.46,z+4.84),(.31,z+5.31),(.071,z+5.86)],24)
    for i in range(9):
        h=z+1.07+.383*i
        r=1.024-.066*i
        turn('gold',0,0,[(.13,h-.1),(r,h),(r-.095,h+.091),(.11,h+.15)],16)
    place()


def lanterns():
    group('Lanterns • suspended silk drums')
    turn('lamp',0,0,[(.238,.14),(.44,.34),(.472,.8),(.41,1.09),(.218,1.28)],12)
    drum('gold',0,0,.04,.252,.15,12)
    drum('gold',0,0,1.22,.25,.21,12)
    drum('ink',0,0,1.34,.055,.58,5)
    for j in range(8):
        a=tau*j/8
        sweep('gold',[(r*cos(a),r*sin(a),z) for r,z in
                      ((.22,.12),(.424,.34),(.454,.81),(.404,1.09),(.218,1.32))],.021,4,False)
    turn('red',0,0,[(.11,-.27),(.042,.02),(.1,.15)],7)
    place([(s*1.97,-7.97,2.58,0) for s in (-1,1)])


def build():
    prepare()
    timber()
    plinth()
    levels=(1.05,7.41,13.67,19.77,25.73,34.22)
    for k,z in enumerate(levels[:5]):
        width=6.67-.795*k
        g=width+1.1
        screens(k,z,width,g+.694)
        brackets(k,z,g)
        roof(k,z,width,g,levels[k+1]-z)
    lanterns()
    peak(levels[-1])


if __name__ == "__main__":
    build()
