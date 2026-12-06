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
        elif pattern == "leaf":
            return 0.12 * math.sin(u * 44.0 + seed) * math.sin(v * 44.0)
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
        rv = roughness + (_noise(u, v) - 0.5) * 0.08 - _tex_mod(u, v) * 0.22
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


def _apply_box_uv(bm, scale=0.22):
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
    _clear_scene()

    m_bronze = _make_pbr_material(
        "AgedBronze",
        (0.462, 0.368, 0.231),
        0.34,
        metallic=0.88,
        normal_scale=0.85,
        clearcoat=0.28,
        clearcoat_rough=0.18,
        pattern="metal",
        seed=1.1,
    )
    m_stone = _make_pbr_material(
        "WeatheredLimestone", (0.649, 0.592, 0.504), 0.84, metallic=0.0, normal_scale=0.95, pattern="stone", seed=2.2
    )
    m_basalt = _make_pbr_material(
        "BasaltPlinth", (0.293, 0.289, 0.271), 0.80, metallic=0.0, normal_scale=1.00, pattern="stone", seed=3.3
    )
    m_foliage = _make_pbr_material(
        "BotanicalFoliage", (0.192, 0.295, 0.142), 0.70, metallic=0.0, normal_scale=1.00, pattern="leaf", seed=4.4
    )
    m_glass = _make_pbr_material(
        "SmokedArchGlass",
        (0.124, 0.185, 0.238),
        0.16,
        metallic=0.16,
        normal_scale=0.60,
        clearcoat=0.68,
        clearcoat_rough=0.06,
        pattern="glass",
        seed=5.5,
    )
    m_copper = _make_pbr_material(
        "PatinatedCopper",
        (0.348, 0.449, 0.365),
        0.41,
        metallic=0.78,
        normal_scale=0.95,
        clearcoat=0.25,
        clearcoat_rough=0.22,
        pattern="metal",
        seed=6.6,
    )
    m_cedar = _make_pbr_material(
        "OiledCedarTimber", (0.387, 0.239, 0.134), 0.60, metallic=0.0, normal_scale=0.90, pattern="wood", seed=7.7
    )
    m_amber = _make_pbr_material(
        "WarmAmberLantern",
        (0.785, 0.628, 0.366),
        0.16,
        metallic=0.05,
        normal_scale=0.55,
        clearcoat=0.45,
        clearcoat_rough=0.12,
        emissive=(1.0, 0.78, 0.42),
        emissive_strength=1.15,
        pattern="glass",
        seed=8.8,
    )

    # 1. BasaltPlinthSteps
    bm_pl = bmesh.new()
    _add_cyl(bm_pl, (0.0, 0.0, 0.92), 11.80, 11.80, 1.84, segs=24)
    _add_cyl(bm_pl, (0.0, 0.0, 1.65), 10.60, 10.60, 1.30, segs=24)
    _add_cyl(bm_pl, (0.0, 0.0, 2.56), 9.25, 9.25, 1.12, segs=24)
    for rz in (0.0, math.pi * 0.5, math.pi, -math.pi * 0.5):
        dx = math.sin(rz)
        dy = -math.cos(rz)
        _add_box(bm_pl, (dx * 11.45, dy * 11.45, 0.40), (5.80, 1.50, 0.80), rot_z=rz)
        _add_box(bm_pl, (dx * 10.75, dy * 10.75, 0.85), (5.20, 1.40, 1.70), rot_z=rz)
        _add_box(bm_pl, (dx * 9.95, dy * 9.95, 1.35), (4.60, 1.30, 2.70), rot_z=rz)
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
        _add_box(bm_pil, (ca * 9.15, sa * 9.15, 3.65), (1.15, 1.05, 0.75), rot_z=ang)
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
            _add_box(pane_bm, (ca * 8.58, sa * 8.58, z0 + 0.44 * h_arch), (2.35, 0.22, h_arch - 0.70), rot_z=rz)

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
    _add_ring_annulus(bm_plnt, 7.45, 8.75, 19.56, 20.54, steps=24)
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
        _add_cyl(bm_dome, (bx, by, 2.55), 0.24, 0.18, 1.56, segs=8)
    for k in range(12):
        ang = k * (2.0 * math.pi / 12.0)
        # Dome rib segments climbing from z=22.50 to 33.70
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
            xf = Matrix.Rotation(ang, 4, "Z") @ Matrix.Translation(Vector((rm, 0.0, zm))) @ Matrix.Rotation(-tilt, 4, "Y")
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


if __name__ == "__main__":
    build()
