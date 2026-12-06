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
    normal_scale=0.7,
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
        n1 = math.sin(u * 25.13 + seed) * math.cos(v * 25.13 - seed * 0.7)
        n2 = math.sin((u + v) * 50.26 + seed * 1.9) * 0.5
        return 0.5 + 0.32 * n1 + 0.18 * n2

    def _mortar(u, v):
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
        d = (_noise(u, v) - 0.5) * 0.12 + _mortar(u, v) * 0.6
        return (albedo[0] + d, albedo[1] + d, albedo[2] + d)

    def mr_fn(u, v):
        rv = roughness + (_noise(u, v) - 0.5) * 0.08 - _mortar(u, v) * 0.25
        rv = max(0.04, min(0.98, rv))
        return (0.0, rv, 0.0)

    def nrm_fn(u, v):
        eps = 1.0 / 64.0
        h0 = _noise(u, v) + _mortar(u, v)
        hx = _noise(u + eps, v) + _mortar(u + eps, v)
        hy = _noise(u, v + eps) + _mortar(u, v + eps)
        dx = (h0 - hx) * 1.6
        dy = (h0 - hy) * 1.6
        return (0.5 + dx, 0.5 + dy, 0.96)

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


def _apply_box_uv(bm, scale=0.25):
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


def _finalize_bm(name, bm, mat, location=(0.0, 0.0, 0.0), rotation=(0.0, 0.0, 0.0)):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    _apply_box_uv(bm)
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
            bmesh.ops.bevel(sub, geom=list(sub.edges), offset=0.02, segments=1, affect="EDGES", clamp_overlap=True)
            xf = (
                Matrix.Rotation(ang, 4, "Z")
                @ Matrix.Translation(Vector((rm, 0.0, zm)))
                @ Matrix.Rotation(-tilt, 4, "Y")
            )
            bmesh.ops.transform(sub, matrix=xf, verts=sub.verts)
            tmp_m = bpy.data.meshes.new("_tmp_rib")
            sub.to_mesh(tmp_m)
            sub.free()
            bm.from_mesh(tmp_m)
            bpy.data.meshes.remove(tmp_m)
    return _finalize_bm(name, bm, mat)


def build():
    _clear_scene()

    m_iron = _make_pbr_material(
        "WroughtIronGallery", (0.181, 0.185, 0.205), 0.40, metallic=0.86, normal_scale=0.70, pattern="metal", seed=1.1
    )
    m_amber = _make_pbr_material(
        "AmberBeaconGlass",
        (0.606, 0.406, 0.170),
        0.22,
        metallic=0.05,
        normal_scale=0.45,
        clearcoat=0.35,
        clearcoat_rough=0.08,
        emissive=(1.0, 0.58, 0.18),
        emissive_strength=1.35,
        pattern="glass",
        seed=2.2,
    )
    m_bronze = _make_pbr_material(
        "AgedBronzeCap",
        (0.339, 0.249, 0.153),
        0.36,
        metallic=0.88,
        normal_scale=0.75,
        clearcoat=0.18,
        clearcoat_rough=0.08,
        pattern="metal",
        seed=3.3,
    )
    m_stone = _make_pbr_material(
        "WeatheredLimestone", (0.565, 0.517, 0.444), 0.83, metallic=0.0, normal_scale=0.80, pattern="stone", seed=4.4
    )
    m_basalt = _make_pbr_material(
        "BasaltPlinth", (0.232, 0.228, 0.214), 0.79, metallic=0.0, normal_scale=0.95, pattern="stone", seed=5.5
    )
    m_glass = _make_pbr_material(
        "SmokedCurtainGlass",
        (0.076, 0.110, 0.139),
        0.12,
        metallic=0.16,
        normal_scale=0.35,
        clearcoat=0.65,
        clearcoat_rough=0.06,
        pattern="glass",
        seed=6.6,
    )

    pi8 = math.pi / 8.0

    # Plinth & Entry Steps
    _make_prism("PlinthBaseOct", 0.0, 1.30, 11.40, 11.40, 8, m_basalt, rot_z=pi8, bevel=0.06)
    _make_prism("PlinthUpperOct", 1.15, 2.45, 10.10, 10.10, 8, m_basalt, rot_z=pi8, bevel=0.06)

    step_specs = [
        (0, 0.42, 11.35, 1.60, 6.80),
        (1, 0.84, 10.65, 1.40, 6.20),
        (2, 1.26, 9.95, 1.30, 5.60),
    ]
    # 0:-Y (glTF +Z), 1:+X, 2:+Y (glTF -Z), 3:-X
    cardinals = [
        (0, 0.0, -1.0, False),
        (1, 1.0, 0.0, True),
        (2, 0.0, 1.0, False),
        (3, -1.0, 0.0, True),
    ]
    for c_idx, dx, dy, is_x in cardinals:
        for s_idx, h, rad, depth, width in step_specs:
            sz = (depth, width, h) if is_x else (width, depth, h)
            _make_beveled_box(
                f"EntryStep_{c_idx}_{s_idx}",
                (dx * rad, dy * rad, 0.5 * h),
                sz,
                m_basalt,
                bevel=0.04,
            )

    # Podium
    _make_prism("PodiumGlassCore", 2.30, 13.00, 7.65, 7.65, 8, m_glass, rot_z=pi8, bevel=0.04)

    for sx in (1, -1):
        for sy_gl in (1, -1):
            y_bl = -sy_gl
            _make_beveled_box(
                f"CornerShoe_{sx}_{sy_gl}", (sx * 6.55, y_bl * 6.55, 3.15), (4.05, 4.05, 1.85), m_basalt, bevel=0.06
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
            _make_beveled_box(f"ArchMullion_{a_idx}_{m_lbl}", (mx, my, 6.25), msz, m_iron, bevel=0.02)
        tsz = (0.28, 5.10, 0.24) if abs(dx) > 0.5 else (5.10, 0.28, 0.24)
        _make_beveled_box(f"ArchTransom_{a_idx}", (dx * 7.28, dy * 7.28, 7.60), tsz, m_iron, bevel=0.02)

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

    _make_cap_rib_segment("CapRib_0", [(6.35, 30.55), (5.75, 32.20)], 0.24, m_iron)
    _make_cap_rib_segment("CapRib_1", [(5.60, 31.95), (3.90, 33.75)], 0.22, m_iron)
    _make_cap_rib_segment("CapRib_2", [(3.83, 33.43), (1.53, 35.09)], 0.20, m_iron)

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


if __name__ == "__main__":
    build()
