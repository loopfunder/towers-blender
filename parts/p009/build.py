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
    normal_scale=0.80,
    clearcoat=0.0,
    clearcoat_rough=0.08,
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
        elif pattern == "metal":
            return 0.06 * math.sin(u * 62.83 + seed)
        elif pattern == "glass":
            fu = (u * 4.0) % 1.0
            fv = (v * 4.0) % 1.0
            if fu < 0.04 or fv < 0.04:
                return -0.10
        return 0.0

    def bc_fn(u, v):
        d = (_noise(u, v) - 0.5) * 0.11 + _tex_mod(u, v) * 0.60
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


def _finalize_bm(name, bm, mat, smooth=False):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if smooth:
        for face in bm.faces:
            face.smooth = True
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
    _clear_scene()

    m_basalt = _make_pbr_material("BasaltConcertPlaza", (0.232, 0.229, 0.213), 0.79, metallic=0.0, normal_scale=0.92, pattern="stone", seed=1.1)
    m_copper = _make_pbr_material("PatinatedCopperShell", (0.180, 0.264, 0.234), 0.51, metallic=0.76, normal_scale=0.88, clearcoat=0.14, clearcoat_rough=0.08, pattern="metal", seed=2.2)
    m_bronze = _make_pbr_material("BrushedAcousticBronze", (0.338, 0.249, 0.153), 0.36, metallic=0.88, normal_scale=0.72, clearcoat=0.22, clearcoat_rough=0.08, pattern="metal", seed=3.3)
    m_steel = _make_pbr_material("BlackenedSteelFrame", (0.181, 0.185, 0.205), 0.40, metallic=0.86, normal_scale=0.68, pattern="metal", seed=4.4)
    m_amber = _make_pbr_material("RecitalAmberGlow", (0.608, 0.408, 0.171), 0.21, metallic=0.05, normal_scale=0.40, clearcoat=0.30, clearcoat_rough=0.08, emissive=(1.0, 0.56, 0.18), emissive_strength=1.15, pattern="glass", seed=5.5)
    m_glass = _make_pbr_material("ConcertSmokedGlass", (0.076, 0.111, 0.139), 0.12, metallic=0.18, normal_scale=0.32, clearcoat=0.70, clearcoat_rough=0.05, pattern="glass", seed=6.6)
    m_stone = _make_pbr_material("TravertinePiers", (0.565, 0.517, 0.444), 0.83, metallic=0.0, normal_scale=0.80, pattern="stone", seed=7.7)

    # 1. Concer_BasaltConcertPlaza (4 cardinal stair flights out to +/-14.15)
    bm_st = bmesh.new()
    for rz in (0.0, math.pi * 0.5, math.pi, -math.pi * 0.5):
        dx, dy = math.sin(rz), -math.cos(rz)
        for h, rad, dep, wid in ((0.52, 13.45, 1.40, 7.20), (1.04, 12.75, 1.40, 6.40), (1.56, 12.05, 1.40, 5.60)):
            _add_box(bm_st, (dx * rad, dy * rad, 0.5 * h), (wid, dep, h), rot_z=rz, bevel=0.03)
    _finalize_bm("Concer_BasaltConcertPlaza", bm_st, m_basalt)

    # 2. PlazaP_BasaltConcertPlaza
    bm_pl = bmesh.new()
    _add_cyl(bm_pl, (0.0, 0.0, 0.85), 13.285, 13.285, 1.70, segs=36, bevel=0.04)
    _add_cyl(bm_pl, (0.0, 0.0, 2.35), 11.95, 11.95, 1.75, segs=36, bevel=0.04)
    _finalize_bm("PlazaP_BasaltConcertPlaza", bm_pl, m_basalt)

    # 3. PlazaTrimBand
    bm_pt = bmesh.new()
    _add_cyl(bm_pt, (0.0, 0.0, 3.25), 11.30, 11.30, 0.55, segs=36, bevel=0.03)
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
        xf = Matrix.Rotation(ang, 4, "Z") @ Matrix.Translation(Vector((rm, 0.0, zm))) @ Matrix.Rotation(-tilt, 4, "Y")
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
            xf = Matrix.Translation(mid) @ Matrix.Rotation(-sy * pitch, 4, "X")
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

    bm_cr = bmesh.new()
    for k in range(12):
        ang = k * (2.0 * math.pi / 12.0)
        peak_fac = 0.5 + 0.5 * math.cos(ang - math.pi * 0.25)
        z_top = 74.0 + 10.4 * (peak_fac ** 1.35)
        r0, z0 = 8.20, 61.50
        r1, z1 = 8.20 + 0.65 + 3.05 * peak_fac + 0.35, z_top
        rm, zm = 0.5 * (r0 + r1), 0.5 * (z0 + z1)
        dr, dz = r1 - r0, z1 - z0
        tilt = math.atan2(dr, dz)
        sub = bmesh.new()
        bmesh.ops.create_cube(sub, size=1.0)
        bmesh.ops.scale(sub, vec=Vector((0.55, 0.45, math.hypot(dr, dz) + 0.20)), verts=sub.verts)
        bmesh.ops.bevel(sub, geom=list(sub.edges), offset=0.03, segments=1, affect="EDGES", clamp_overlap=True)
        xf = Matrix.Rotation(ang, 4, "Z") @ Matrix.Translation(Vector((rm, 0.0, zm))) @ Matrix.Rotation(-tilt, 4, "Y")
        _merge_sub(bm_cr, sub, xf)
    _finalize_bm("CrownR_BrushedAcousticBronze", bm_cr, m_bronze)


if __name__ == "__main__":
    build()
