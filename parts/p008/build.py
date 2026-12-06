import math
import bmesh
import bpy
from mathutils import Matrix, Vector


def _clear_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for mesh in list(bpy.data.meshes):
        bpy.data.meshes.remove(mesh)
    for mat in list(bpy.data.materials):
        bpy.data.materials.remove(mat)
    for img in list(bpy.data.images):
        bpy.data.images.remove(img)


def _make_tex_image(name, w, h, fn, srgb=True):
    img = bpy.data.images.new(name, width=w, height=h, alpha=True)
    if not srgb:
        img.colorspace_settings.name = "Non-Color"
    buf = [0.0] * (w * h * 4)
    idx = 0
    for j in range(h):
        v = j / max(1, h - 1)
        for i in range(w):
            u = i / max(1, w - 1)
            r, g, b = fn(u, v)
            buf[idx] = max(0.0, min(1.0, r))
            buf[idx + 1] = max(0.0, min(1.0, g))
            buf[idx + 2] = max(0.0, min(1.0, b))
            buf[idx + 3] = 1.0
            idx += 4
    img.pixels.foreach_set(buf)
    img.pack()
    return img


def _make_pbr_material(
    name,
    albedo,
    roughness,
    metallic=0.0,
    normal_scale=0.85,
    clearcoat=0.0,
    clearcoat_rough=0.10,
    emissive=None,
    emissive_strength=0.0,
    pattern="stone",
    seed=1.0,
):
    mat = bpy.data.materials.new(name=name)
    if mat.node_tree is None:
        mat.use_nodes = True
    mat.use_backface_culling = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    if bsdf is None:
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")

    bsdf.inputs["Metallic"].default_value = float(metallic)
    if clearcoat > 0.0:
        bsdf.inputs["Coat Weight"].default_value = float(clearcoat)
        bsdf.inputs["Coat Roughness"].default_value = float(clearcoat_rough)
    if emissive is not None and emissive_strength > 0.0:
        bsdf.inputs["Emission Color"].default_value = (*emissive, 1.0)
        bsdf.inputs["Emission Strength"].default_value = float(emissive_strength)

    def _noise(u, v):
        return 0.5 + 0.30 * math.sin(u * 25.13 + seed) * math.cos(v * 25.13 - seed) + 0.18 * math.sin((u + v) * 50.26)

    def _tex_mod(u, v):
        if pattern == "stone":
            row = int(v * 6.0)
            fu = (u * 3.0 + (0.5 if row % 2 else 0.0)) % 1.0
            fv = (v * 6.0) % 1.0
            if fu < 0.05 or fv < 0.08:
                return -0.14
        elif pattern == "wood":
            return 0.09 * math.sin(u * 37.7 + math.sin(v * 12.56) * 0.8)
        elif pattern == "cloth":
            return 0.08 * math.sin(u * 50.26) * math.sin(v * 50.26)
        elif pattern == "metal":
            return 0.05 * math.sin(u * 62.83 + seed)
        elif pattern == "glass":
            fu = (u * 4.0) % 1.0
            fv = (v * 4.0) % 1.0
            if fu < 0.04 or fv < 0.04:
                return -0.10
        return 0.0

    def bc_fn(u, v):
        d = (_noise(u, v) - 0.5) * 0.11 + _tex_mod(u, v) * 0.65
        return (albedo[0] + d, albedo[1] + d, albedo[2] + d)

    def mr_fn(u, v):
        rv = roughness + (_noise(u, v) - 0.5) * 0.08 - _tex_mod(u, v) * 0.20
        return (0.0, max(0.04, min(0.98, rv)), 0.0)

    def nrm_fn(u, v):
        eps = 1.0 / 64.0
        h0 = _noise(u, v) + _tex_mod(u, v)
        hx = _noise(u + eps, v) + _tex_mod(u + eps, v)
        hy = _noise(u, v + eps) + _tex_mod(u, v + eps)
        return (0.5 + (h0 - hx) * 1.5, 0.5 + (h0 - hy) * 1.5, 0.96)

    tc = nt.nodes.new("ShaderNodeTexCoord")

    t_bc = nt.nodes.new("ShaderNodeTexImage")
    t_bc.image = _make_tex_image(f"{name}_albedo", 64, 64, bc_fn, srgb=True)
    nt.links.new(tc.outputs["UV"], t_bc.inputs["Vector"])
    nt.links.new(t_bc.outputs["Color"], bsdf.inputs["Base Color"])

    t_mr = nt.nodes.new("ShaderNodeTexImage")
    t_mr.image = _make_tex_image(f"{name}_rough", 64, 64, mr_fn, srgb=False)
    nt.links.new(tc.outputs["UV"], t_mr.inputs["Vector"])
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(t_mr.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])

    t_nrm = nt.nodes.new("ShaderNodeTexImage")
    t_nrm.image = _make_tex_image(f"{name}_normal", 64, 64, nrm_fn, srgb=False)
    nt.links.new(tc.outputs["UV"], t_nrm.inputs["Vector"])
    nmap = nt.nodes.new("ShaderNodeNormalMap")
    nmap.inputs["Strength"].default_value = float(normal_scale)
    nt.links.new(t_nrm.outputs["Color"], nmap.inputs["Color"])
    nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    return mat


def _apply_box_uv(bm, scale=0.20):
    uv_layer = bm.loops.layers.uv.verify()
    for face in bm.faces:
        n = face.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in face.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                loop[uv_layer].uv = (co.x * scale, co.y * scale)
            elif ax >= ay and ax >= az:
                loop[uv_layer].uv = (co.y * scale, co.z * scale)
            else:
                loop[uv_layer].uv = (co.x * scale, co.z * scale)


def _finalize_bm(name, bm, mat):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    _apply_box_uv(bm)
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
    _clear_scene()

    m_basalt = _make_pbr_material("BasaltPlinth", (0.293, 0.289, 0.271), 0.80, metallic=0.0, normal_scale=1.00, pattern="stone", seed=1.1)
    m_iron = _make_pbr_material("CastIronFrame", (0.259, 0.258, 0.274), 0.44, metallic=0.86, normal_scale=0.80, clearcoat=0.18, clearcoat_rough=0.28, pattern="metal", seed=2.2)
    m_stone = _make_pbr_material("WeatheredLimestone", (0.649, 0.592, 0.504), 0.84, metallic=0.0, normal_scale=0.95, pattern="stone", seed=3.3)
    m_copper = _make_pbr_material("PatinatedCopper", (0.348, 0.449, 0.365), 0.41, metallic=0.78, normal_scale=0.95, clearcoat=0.25, clearcoat_rough=0.22, pattern="metal", seed=4.4)
    m_cedar = _make_pbr_material("OiledCedarTimber", (0.387, 0.239, 0.134), 0.60, metallic=0.0, normal_scale=0.90, pattern="wood", seed=5.5)
    m_glass = _make_pbr_material("SmokedArchGlass", (0.124, 0.185, 0.238), 0.16, metallic=0.16, normal_scale=0.60, clearcoat=0.68, clearcoat_rough=0.06, pattern="glass", seed=6.6)
    m_amber = _make_pbr_material("WarmAmberLantern", (0.785, 0.628, 0.366), 0.16, metallic=0.05, normal_scale=0.55, clearcoat=0.45, clearcoat_rough=0.12, emissive=(1.0, 0.78, 0.42), emissive_strength=1.15, pattern="glass", seed=7.7)
    m_cloth = _make_pbr_material("WeatheredSailcloth", (0.602, 0.536, 0.428), 0.87, metallic=0.0, normal_scale=0.90, pattern="cloth", seed=8.8)

    pi8 = math.pi / 8.0

    # 1. BasaltBastionPlinth
    bm_pl = bmesh.new()
    _add_cyl(bm_pl, (0.0, 0.0, 4.0035), 10.65, 7.85, 8.007, segs=8, rot_z=pi8, bevel=0.04)
    _add_cyl(bm_pl, (0.0, 0.0, 0.50), 10.65, 10.65, 1.00, segs=8, rot_z=pi8, bevel=0.04)
    for k in range(8):
        ang = k * (math.pi / 4.0) + pi8
        _add_box(bm_pl, (math.cos(ang) * 8.65, math.sin(ang) * 8.65, 3.92), (1.35, 0.90, 7.30), rot_z=ang, rot_y=0.22, bevel=0.03)
    # Front-right diagonal entry portal (-45 deg -> +X, -Y_bl)
    d_ang = -math.pi * 0.25
    _add_box(bm_pl, (math.cos(d_ang) * 9.50, math.sin(d_ang) * 9.50, 1.00), (2.20, 4.20, 2.00), rot_z=d_ang, bevel=0.04)
    _add_arch(bm_pl, (math.cos(d_ang) * 8.50, math.sin(d_ang) * 8.50, 1.80), d_ang + math.pi * 0.5, span=2.40, height=4.40, depth=1.60, thick=0.55)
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
    _add_box(bm_amb, (math.cos(d_ang) * 8.20, math.sin(d_ang) * 8.20, 3.60), (0.90, 2.10, 2.90), rot_z=d_ang)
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
    _add_box(bm_ir, (math.cos(d_ang) * 8.45, math.sin(d_ang) * 8.45, 3.45), (0.50, 2.30, 2.70), rot_z=d_ang)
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
    hub_r = 8.16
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
    bm_sail = bmesh.new()
    # Gallery deck ring at Z=39.4..39.75
    _add_ring_annulus(bm_tim, 5.45, 7.45, 39.40, 39.75, steps=24)

    # Spiral exterior timber stair from Z=2.075 up to Z=39.6
    n_steps = 88
    for s in range(n_steps):
        t = s / (n_steps - 1)
        ang = -0.35 + t * (2.65 * math.pi)
        sz = 2.15 + t * 37.35
        r_shaft = 7.45 - t * 1.95
        r_mid = r_shaft + 0.85
        ca, sa = math.cos(ang), math.sin(ang)
        _add_box(bm_tim, (ca * r_mid, sa * r_mid, sz), (2.30, 0.85, 0.24), rot_z=ang, bevel=0.02)
        # Outer handrail post
        _add_box(bm_tim, (ca * (r_mid + 0.90), sa * (r_mid + 0.90), sz + 0.55), (0.14, 0.14, 1.25), rot_z=ang)
        if s < n_steps - 1:
            t_next = (s + 1) / (n_steps - 1)
            ang2 = -0.35 + t_next * (2.65 * math.pi)
            r2 = (7.45 - t_next * 1.95) + 1.75
            z2 = 2.15 + t_next * 37.35 + 1.10
            p1 = Vector((ca * (r_mid + 0.90), sa * (r_mid + 0.90), sz + 1.10))
            p2 = Vector((math.cos(ang2) * r2, math.sin(ang2) * r2, z2))
            mid = 0.5 * (p1 + p2)
            diff = p2 - p1
            seg_len = diff.length + 0.10
            yaw = math.atan2(diff.y, diff.x)
            pitch = math.atan2(diff.z, math.hypot(diff.x, diff.y))
            _add_box(bm_tim, mid, (seg_len, 0.14, 0.14), rot_z=yaw, rot_y=-pitch)

    # 4 Windmill Sails centered at hub (hx, hy, hz) in plane perpendicular to d_ang
    sail_base_xf = Matrix.Translation(Vector((hx, hy, hz))) @ Matrix.Rotation(d_ang, 4, "Z")
    for b in range(4):
        b_ang = b * (math.pi * 0.5) + (math.pi / 6.0)
        b_xf = sail_base_xf @ Matrix.Rotation(b_ang, 4, "X")
        # Main timber spar from hub (z=0) to r=11.65
        _add_box_xf(bm_tim, b_xf @ Matrix.Translation(Vector((0.0, 0.0, 5.85))), (0.28, 0.28, 11.70))
        # Lattice frame bars (leading/trailing rails + 14 cross rungs + inner grid)
        _add_box_xf(bm_tim, b_xf @ Matrix.Translation(Vector((0.0, 1.45, 6.50))), (0.14, 0.14, 10.00))
        _add_box_xf(bm_tim, b_xf @ Matrix.Translation(Vector((0.0, 0.50, 6.50))), (0.12, 0.12, 10.00))
        _add_box_xf(bm_tim, b_xf @ Matrix.Translation(Vector((0.0, -0.55, 6.50))), (0.14, 0.14, 10.00))
        for r_idx in range(15):
            rz = 1.60 + r_idx * 0.70
            _add_box_xf(bm_tim, b_xf @ Matrix.Translation(Vector((0.0, 0.45, rz))), (0.14, 2.05, 0.14))
        # Cambered canvas sailcloth panel attached directly to spar & rungs
        _add_box_xf(bm_sail, b_xf @ Matrix.Translation(Vector((0.06, 0.95, 6.50))), (0.06, 0.96, 9.80))
        _add_box_xf(bm_sail, b_xf @ Matrix.Translation(Vector((0.08, 0.00, 6.50))), (0.06, 0.96, 9.80))

    _finalize_bm("SculptedTimberSailsAndGallery", bm_tim, m_cedar)
    _finalize_bm("WeatheredCanvasSailcloth", bm_sail, m_cloth)


if __name__ == "__main__":
    build()
