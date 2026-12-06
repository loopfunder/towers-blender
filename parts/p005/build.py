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
    normal_scale=0.75,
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


def _finalize_bm(name, bm, mat, location=(0.0, 0.0, 0.0)):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    _apply_box_uv(bm)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = Vector(location)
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


def _add_box(bm, center, size, rot_z=0.0, rot_y=0.0, bevel=0.02):
    sub = bmesh.new()
    bmesh.ops.create_cube(sub, size=1.0)
    bmesh.ops.scale(sub, vec=Vector(size), verts=sub.verts)
    if bevel > 0.0:
        bmesh.ops.bevel(sub, geom=list(sub.edges), offset=bevel, segments=1, affect="EDGES", clamp_overlap=True)
    xf = Matrix.Translation(Vector(center)) @ Matrix.Rotation(rot_z, 4, "Z") @ Matrix.Rotation(rot_y, 4, "Y")
    _merge_sub(bm, sub, xf)


def _add_cyl(bm, center, r1, r2, height, segs=12, rot_z=0.0, bevel=0.0):
    sub = bmesh.new()
    bmesh.ops.create_cone(sub, cap_ends=True, cap_tris=False, segments=segs, radius1=r1, radius2=r2, depth=height)
    if bevel > 0.0:
        bmesh.ops.bevel(sub, geom=list(sub.edges), offset=bevel, segments=1, affect="EDGES", clamp_overlap=True)
    xf = Matrix.Translation(Vector(center)) @ Matrix.Rotation(rot_z, 4, "Z")
    _merge_sub(bm, sub, xf)


def _add_arch(bm, center, rot_z, span, height, depth, thick, segments=8):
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


def _add_square_ring(bm, half_w, thick, z0, z1, bevel=0.02):
    h = z1 - z0
    zc = 0.5 * (z0 + z1)
    bar_len = 2.0 * half_w
    off = half_w - 0.5 * thick
    _add_box(bm, (0.0, off, zc), (bar_len, thick, h), bevel=bevel)
    _add_box(bm, (0.0, -off, zc), (bar_len, thick, h), bevel=bevel)
    _add_box(bm, (off, 0.0, zc), (thick, bar_len - 1.2 * thick, h), bevel=bevel)
    _add_box(bm, (-off, 0.0, zc), (thick, bar_len - 1.2 * thick, h), bevel=bevel)


def _make_lathe(name, profile_rz, mat, steps=16):
    bm = bmesh.new()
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
    return _finalize_bm(name, bm, mat)


def _build_tier(
    prefix,
    z0,
    z_top,
    hw,
    glass_hw,
    trim_hw,
    planter_hw,
    fol_hw,
    pergola_hw,
    bay_count,
    has_pergola,
    mats,
    z_perg_top=None,
    z_fol_range=None,
):
    m_stone, m_bronze, m_cedar, m_fol, m_glass, m_basalt = mats
    glass_top = z_top - 0.925 if has_pergola else z_top - 0.125
    # 1. GlassCore
    bm_g = bmesh.new()
    _add_box(bm_g, (0.0, 0.0, 0.5 * (z0 + 0.05 + glass_top)), (2.0 * glass_hw, 2.0 * glass_hw, glass_top - (z0 + 0.05)), bevel=0.04)
    _finalize_bm(f"{prefix}_GlassCore", bm_g, m_glass)

    # 2. WarmSandstone (corner cylindrical piers + arched bays + cornice slab)
    bm_s = bmesh.new()
    pier_r = 1.05 if hw > 6.5 else 0.85
    pier_c = hw - pier_r
    pier_h = z_top - z0 - 0.35
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            _add_cyl(bm_s, (sx * pier_c, sy * pier_c, z0 + 0.5 * pier_h), pier_r, pier_r, pier_h, segs=12, bevel=0.04)

    # Cornice slab at top of tier
    corn_z0 = z_top - 1.15
    _add_box(bm_s, (0.0, 0.0, 0.5 * (corn_z0 + z_top)), (2.0 * hw, 2.0 * hw, z_top - corn_z0), bevel=0.05)

    # Arched bays on 4 sides
    arch_wall_r = hw - 0.55
    arch_h = corn_z0 - z0 + 0.25
    bay_span_total = 2.0 * (pier_c - pier_r * 0.4)
    each_bay = bay_span_total / bay_count
    arch_thick = 0.42 if hw > 6.5 else 0.34
    arch_inner = each_bay - 2.0 * arch_thick
    for side_idx, rz in enumerate((0.0, math.pi * 0.5, math.pi, -math.pi * 0.5)):
        dx = math.sin(rz)
        dy = -math.cos(rz)
        tx = math.cos(rz)
        ty = math.sin(rz)
        for b in range(bay_count):
            off = -0.5 * bay_span_total + (b + 0.5) * each_bay
            cx = dx * arch_wall_r + tx * off
            cy = dy * arch_wall_r + ty * off
            _add_arch(bm_s, (cx, cy, z0), rz, span=arch_inner, height=arch_h, depth=0.90, thick=arch_thick, segments=8)
    _finalize_bm(f"{prefix}_WarmSandstone", bm_s, m_stone)

    # 3. DarkBronzeTrim (mullions & transoms inside bays, seated into GlassCore & Sandstone)
    bm_b = bmesh.new()
    trim_r = glass_hw + 0.04
    bz0 = z0
    bz1 = corn_z0 + 0.15
    for rz in (0.0, math.pi * 0.5, math.pi, -math.pi * 0.5):
        dx = math.sin(rz)
        dy = -math.cos(rz)
        tx = math.cos(rz)
        ty = math.sin(rz)
        for b in range(bay_count):
            off = -0.5 * bay_span_total + (b + 0.5) * each_bay
            cx = dx * trim_r + tx * off
            cy = dy * trim_r + ty * off
            _add_box(bm_b, (cx, cy, 0.5 * (bz0 + bz1)), (0.14, 0.24, bz1 - bz0), rot_z=rz, bevel=0.0)
            _add_box(bm_b, (cx, cy, bz0 + 0.55 * (bz1 - bz0)), (each_bay * 0.72, 0.24, 0.18), rot_z=rz, bevel=0.0)
    _finalize_bm(f"{prefix}_DarkBronzeTrim", bm_b, m_bronze)

    if not has_pergola:
        return

    # 4. PlanterBox
    p_z0 = z_top - 0.96
    p_z1 = z_top - 0.20
    bm_p = bmesh.new()
    _add_square_ring(bm_p, planter_hw, 0.85, p_z0, p_z1, bevel=0.02)
    _finalize_bm(f"{prefix}_PlanterBox", bm_p, m_basalt)

    # 5. BotanicalFoliage (icosphere shrubs anchored into PlanterBox)
    bm_f = bmesh.new()
    fz0, fz1 = z_fol_range
    shrub_r_base = 0.54 if hw > 7.0 else 0.46
    shrub_pos_r = planter_hw - 0.425
    n_shrubs = 4 if bay_count == 2 else 3
    for side in range(4):
        rz = side * math.pi * 0.5
        dx = math.sin(rz)
        dy = -math.cos(rz)
        tx = math.cos(rz)
        ty = math.sin(rz)
        for s in range(n_shrubs):
            t_off = (-0.65 + 1.30 * (s / max(1, n_shrubs - 1))) * (shrub_pos_r - 0.7)
            cx = dx * shrub_pos_r + tx * t_off
            cy = dy * shrub_pos_r + ty * t_off
            sr = shrub_r_base * (0.95 + 0.18 * math.sin(s * 2.1 + side))
            zc = max(p_z1 - sr * 0.55, 0.5 * (fz0 + fz1) - 0.20)
            if s == 1 and side == 0:
                zc = min(zc, p_z1 - 0.08)
            sub = bmesh.new()
            bmesh.ops.create_icosphere(sub, subdivisions=1, radius=sr)
            bmesh.ops.scale(sub, vec=Vector((1.1, 1.0, 1.35)), verts=sub.verts)
            _merge_sub(bm_f, sub, Matrix.Translation(Vector((cx, cy, zc))))
    _finalize_bm(f"{prefix}_BotanicalFoliage", bm_f, m_fol)

    # 6. OiledCedarTimber (pergola posts, sloped rafters, purlin beams - deduplicated corners)
    bm_c = bmesh.new()
    pz0 = z_top - 0.265
    pz1 = z_perg_top
    post_r = pergola_hw - 0.45
    inner_wall_r = hw - 2.65
    rafter_h = pz1 - 0.45
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            _add_box(bm_c, (sx * post_r, sy * post_r, 0.5 * (pz0 + rafter_h + 0.10)), (0.24, 0.24, rafter_h - pz0 + 0.15), bevel=0.0)
    for side in range(4):
        rz = side * math.pi * 0.5
        dx = math.sin(rz)
        dy = -math.cos(rz)
        tx = math.cos(rz)
        ty = math.sin(rz)
        _add_box(bm_c, (dx * post_r, dy * post_r, 0.5 * (pz0 + rafter_h + 0.10)), (0.24, 0.24, rafter_h - pz0 + 0.15), rot_z=rz, bevel=0.0)
        _add_box(bm_c, (dx * post_r, dy * post_r, rafter_h), (2.0 * post_r + 0.24, 0.28, 0.30), rot_z=rz, bevel=0.0)
        n_raf = 5 if bay_count == 2 else 4
        for r_i in range(n_raf):
            t_off = (-0.80 + 1.60 * (r_i / max(1, n_raf - 1))) * (post_r - 0.35)
            rmid = 0.5 * (pergola_hw + inner_wall_r)
            rx = dx * rmid + tx * t_off
            ry = dy * rmid + ty * t_off
            r_span = pergola_hw - inner_wall_r + 0.4
            dz = pz1 - rafter_h
            ang_slope = math.atan2(dz, r_span)
            sub = bmesh.new()
            bmesh.ops.create_cube(sub, size=1.0)
            bmesh.ops.scale(sub, vec=Vector((0.20, math.hypot(r_span, dz), 0.24)), verts=sub.verts)
            xf = (
                Matrix.Translation(Vector((rx, ry, 0.5 * (rafter_h + pz1))))
                @ Matrix.Rotation(rz, 4, "Z")
                @ Matrix.Rotation(ang_slope, 4, "X")
            )
            _merge_sub(bm_c, sub, xf)
    _finalize_bm(f"{prefix}_OiledCedarTimber", bm_c, m_cedar)


def build():
    _clear_scene()

    m_basalt = _make_pbr_material(
        "BasaltFoundation", (0.232, 0.229, 0.213), 0.79, metallic=0.0, normal_scale=0.92, pattern="stone", seed=1.1
    )
    m_bronze = _make_pbr_material(
        "DarkBronzeTrim",
        (0.339, 0.250, 0.153),
        0.36,
        metallic=0.88,
        normal_scale=0.70,
        clearcoat=0.18,
        clearcoat_rough=0.08,
        pattern="metal",
        seed=2.2,
    )
    m_cedar = _make_pbr_material(
        "OiledCedarTimber", (0.304, 0.182, 0.096), 0.57, metallic=0.0, normal_scale=0.78, pattern="wood", seed=3.3
    )
    m_sand = _make_pbr_material(
        "WarmSandstone", (0.585, 0.456, 0.315), 0.83, metallic=0.0, normal_scale=0.82, pattern="stone", seed=4.4
    )
    m_amber = _make_pbr_material(
        "ReadingLanternGlass",
        (0.608, 0.408, 0.171),
        0.21,
        metallic=0.05,
        normal_scale=0.40,
        clearcoat=0.30,
        clearcoat_rough=0.08,
        emissive=(1.0, 0.60, 0.22),
        emissive_strength=1.35,
        pattern="glass",
        seed=5.5,
    )
    m_foliage = _make_pbr_material(
        "BotanicalFoliage", (0.187, 0.246, 0.141), 0.77, metallic=0.0, normal_scale=0.95, pattern="leaf", seed=6.6
    )
    m_glass = _make_pbr_material(
        "SmokedLoggiaGlass",
        (0.076, 0.111, 0.139),
        0.12,
        metallic=0.16,
        normal_scale=0.35,
        clearcoat=0.65,
        clearcoat_rough=0.06,
        pattern="glass",
        seed=7.7,
    )

    # Plinth & Entry Stairs
    bm_entry = bmesh.new()
    for rz in (0.0, math.pi * 0.5, math.pi, -math.pi * 0.5):
        dx = math.sin(rz)
        dy = -math.cos(rz)
        for s_idx, (h, rad, depth, width) in enumerate(((0.45, 13.30, 1.50, 7.60), (0.90, 12.65, 1.40, 6.80), (1.35, 12.00, 1.30, 6.00))):
            _add_box(bm_entry, (dx * rad, dy * rad, 0.5 * h), (width, depth, h), rot_z=rz, bevel=0.04)
    _finalize_bm("EntryS_BasaltFoundation", bm_entry, m_basalt)

    bm_plinth = bmesh.new()
    _add_cyl(bm_plinth, (0.0, 0.0, 0.725), 13.80, 13.80, 1.45, segs=8, rot_z=math.pi / 8.0, bevel=0.06)
    _add_cyl(bm_plinth, (0.0, 0.0, 2.00), 12.45, 12.45, 1.42, segs=8, rot_z=math.pi / 8.0, bevel=0.06)
    _finalize_bm("Plinth_BasaltFoundation", bm_plinth, m_basalt)

    mats = (m_sand, m_bronze, m_cedar, m_foliage, m_glass, m_basalt)
    _build_tier("T1", 2.425, 12.40, 10.75, 9.70, 10.53, 10.36, 10.531, 10.93, 2, True, mats, z_perg_top=15.23, z_fol_range=(11.759, 13.377))
    _build_tier("T2", 11.025, 20.90, 9.20, 8.15, 8.98, 8.81, 8.947, 9.38, 2, True, mats, z_perg_top=23.73, z_fol_range=(20.329, 22.32))
    _build_tier("T3", 19.525, 29.40, 7.65, 6.60, 7.43, 7.26, 7.435, 7.83, 2, True, mats, z_perg_top=32.23, z_fol_range=(28.70, 30.698))
    _build_tier("T4", 28.025, 37.90, 6.20, 5.15, 5.98, 5.81, 5.983, 6.38, 2, True, mats, z_perg_top=40.73, z_fol_range=(37.438, 38.794))
    _build_tier("T5", 36.525, 45.80, 4.85, 3.80, 4.63, 4.60, 4.436, 4.80, 1, False, mats)

    # Top Garden Parapet, Trough & Shrubs
    bm_par = bmesh.new()
    _add_square_ring(bm_par, 4.66, 0.56, 45.56, 46.54, bevel=0.03)
    _finalize_bm("TopGardenParapet", bm_par, m_sand)

    bm_trough = bmesh.new()
    _add_square_ring(bm_trough, 4.375, 0.55, 45.56, 46.28, bevel=0.02)
    _finalize_bm("TopGardenTrough", bm_trough, m_basalt)

    bm_tfol = bmesh.new()
    for side in range(4):
        rz = side * math.pi * 0.5
        dx = math.sin(rz)
        dy = -math.cos(rz)
        tx = math.cos(rz)
        ty = math.sin(rz)
        for s in range(3):
            off = (-1.0 + s) * 2.1
            sub = bmesh.new()
            bmesh.ops.create_icosphere(sub, subdivisions=1, radius=0.45)
            _merge_sub(bm_tfol, sub, Matrix.Translation(Vector((dx * 4.0 + tx * off, dy * 4.0 + ty * off, 46.30 + (0.38 if s == 1 else 0.0)))))
    _finalize_bm("TopShr_BotanicalFoliage", bm_tfol, m_foliage)

    # Crowning Reading Lantern
    bm_lbase = bmesh.new()
    _add_cyl(bm_lbase, (0.0, 0.0, 46.45), 3.75, 3.75, 1.90, segs=8, rot_z=math.pi / 8.0, bevel=0.04)
    _finalize_bm("LanternBaseOct", bm_lbase, m_sand)

    bm_lcore = bmesh.new()
    _add_cyl(bm_lcore, (0.0, 0.0, 49.80), 2.85, 2.85, 5.15, segs=8, rot_z=math.pi / 8.0, bevel=0.02)
    _finalize_bm("ReadingLanternCore", bm_lcore, m_amber)

    bm_lcedar = bmesh.new()
    for k in range(8):
        ang = k * (math.pi / 4.0) + math.pi / 8.0
        _add_box(bm_lcedar, (math.cos(ang) * 3.10, math.sin(ang) * 3.10, 49.82), (0.28, 0.28, 5.34), rot_z=ang, bevel=0.0)
    _add_cyl(bm_lcedar, (0.0, 0.0, 52.32), 4.55, 4.55, 0.36, segs=8, rot_z=math.pi / 8.0, bevel=0.02)
    _finalize_bm("Lanter_OiledCedarTimber", bm_lcedar, m_cedar)

    bm_lbrz = bmesh.new()
    for k in range(8):
        ang = k * (math.pi / 4.0)
        _add_box(bm_lbrz, (math.cos(ang) * 2.64, math.sin(ang) * 2.64, 49.85), (0.22, 0.16, 5.10), rot_z=ang, bevel=0.0)
    _add_cyl(bm_lbrz, (0.0, 0.0, 50.30), 2.95, 2.95, 0.18, segs=8, rot_z=math.pi / 8.0, bevel=0.0)
    _add_cyl(bm_lbrz, (0.0, 0.0, 53.92), 4.68, 0.95, 3.02, segs=8, rot_z=math.pi / 8.0, bevel=0.02)
    _finalize_bm("Lanter_DarkBronzeTrim", bm_lbrz, m_bronze)

    bm_rrib = bmesh.new()
    for k in range(8):
        ang = k * (math.pi / 4.0) + math.pi / 8.0
        r_bot, z_bot = 4.68, 52.35
        r_top, z_top = 0.95, 55.48
        rm = 0.5 * (r_bot + r_top)
        zm = 0.5 * (z_bot + z_top)
        dr = r_top - r_bot
        dz = z_top - z_bot
        tilt = math.atan2(dr, dz)
        sub = bmesh.new()
        bmesh.ops.create_cube(sub, size=1.0)
        bmesh.ops.scale(sub, vec=Vector((0.24, 0.24, math.hypot(dr, dz) + 0.10)), verts=sub.verts)
        xf = Matrix.Rotation(ang, 4, "Z") @ Matrix.Translation(Vector((rm, 0.0, zm))) @ Matrix.Rotation(-tilt, 4, "Y")
        _merge_sub(bm_rrib, sub, xf)
    _finalize_bm("RoofRi_OiledCedarTimber", bm_rrib, m_cedar)

    _make_lathe(
        "ReadingLanternFinial",
        [(0.98, 55.25), (0.95, 55.55), (0.45, 55.85), (0.28, 56.25), (0.05, 56.85)],
        m_bronze,
        steps=16,
    )


if __name__ == "__main__":
    build()
