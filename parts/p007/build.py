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


def _make_pbr_material(name, albedo, roughness, metallic=0.0, pattern="stone", seed=1.0):
    mat = bpy.data.materials.new(name=name)
    if mat.node_tree is None:
        mat.use_nodes = True
    mat.use_backface_culling = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    if bsdf is None:
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")

    bsdf.inputs["Metallic"].default_value = float(metallic)

    def _noise(u, v):
        return 0.5 + 0.30 * math.sin(u * 25.13 + seed) * math.cos(v * 25.13 - seed) + 0.18 * math.sin((u + v) * 50.26)

    def _tex_mod(u, v):
        if pattern == "water":
            return 0.08 * math.sin(u * 31.4 + math.cos(v * 31.4))
        if pattern == "metal":
            return 0.05 * math.sin(u * 50.26 + seed)
        return 0.06 * math.sin(u * 18.8 + seed) * math.sin(v * 18.8)

    def bc_fn(u, v):
        d = (_noise(u, v) - 0.5) * 0.10 + _tex_mod(u, v) * 0.5
        return (albedo[0] + d, albedo[1] + d, albedo[2] + d)

    def mr_fn(u, v):
        rv = roughness + (_noise(u, v) - 0.5) * 0.07 - _tex_mod(u, v) * 0.15
        return (0.0, max(0.04, min(0.98, rv)), 0.0)

    def nrm_fn(u, v):
        eps = 1.0 / 64.0
        h0 = _noise(u, v) + _tex_mod(u, v)
        hx = _noise(u + eps, v) + _tex_mod(u + eps, v)
        hy = _noise(u, v + eps) + _tex_mod(u, v + eps)
        return (0.5 + (h0 - hx) * 1.4, 0.5 + (h0 - hy) * 1.4, 0.96)

    tc = nt.nodes.new("ShaderNodeTexCoord")

    t_bc = nt.nodes.new("ShaderNodeTexImage")
    t_bc.image = _make_tex_image(f"{name}-Color", 64, 64, bc_fn, srgb=True)
    nt.links.new(tc.outputs["UV"], t_bc.inputs["Vector"])
    nt.links.new(t_bc.outputs["Color"], bsdf.inputs["Base Color"])

    t_mr = nt.nodes.new("ShaderNodeTexImage")
    t_mr.image = _make_tex_image(f"{name}-Roughness", 64, 64, mr_fn, srgb=False)
    nt.links.new(tc.outputs["UV"], t_mr.inputs["Vector"])
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(t_mr.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])

    t_nrm = nt.nodes.new("ShaderNodeTexImage")
    t_nrm.image = _make_tex_image(f"{name}-Normal", 64, 64, nrm_fn, srgb=False)
    nt.links.new(tc.outputs["UV"], t_nrm.inputs["Vector"])
    nmap = nt.nodes.new("ShaderNodeNormalMap")
    nmap.inputs["Strength"].default_value = 0.85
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


def _make_beveled_box(name, center, size, mat, bevel=0.12, segments=2):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector(size), verts=bm.verts)
    if bevel > 0.0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel, segments=segments, affect="EDGES", clamp_overlap=True)
    return _finalize_bm(name, bm, mat, location=center)


def _make_lathe(name, profile_rz, mat, steps=24, location=(0.0, 0.0, 0.0)):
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
    return _finalize_bm(name, bm, mat, location=location)


def _make_spandrel_arch(name, center, rot_z, span_out, span_in, z0, z_spring, z_top, depth, mat, segs=24):
    bm = bmesh.new()
    half_out = span_out * 0.5
    half_in = span_in * 0.5
    hy = depth * 0.5
    hy_m = hy * 0.80
    arch_r_in = half_in
    arch_r_out = half_out
    rise_in = (z_top - 0.85) - z_spring
    rise_out = z_top - z_spring

    in_pts = [(-half_in, z0), (-half_in, z_spring)]
    out_pts = [(-half_out, z0), (-half_out, z_spring)]
    for i in range(1, segs):
        ang = math.pi - (math.pi * i / segs)
        in_pts.append((math.cos(ang) * arch_r_in, z_spring + math.sin(ang) * rise_in))
        out_pts.append((math.cos(ang) * arch_r_out, z_spring + math.sin(ang) * rise_out))
    in_pts.extend([(half_in, z_spring), (half_in, z0)])
    out_pts.extend([(half_out, z_spring), (half_out, z0)])

    f_in = [bm.verts.new((x, -hy_m, z)) for (x, z) in in_pts]
    f_out = [bm.verts.new((x, -hy, z)) for (x, z) in out_pts]
    b_in = [bm.verts.new((x, hy_m, z)) for (x, z) in in_pts]
    b_out = [bm.verts.new((x, hy, z)) for (x, z) in out_pts]

    n = len(in_pts)
    for i in range(n - 1):
        bm.faces.new((f_in[i], f_out[i], f_out[i + 1], f_in[i + 1]))
        bm.faces.new((b_in[i + 1], b_out[i + 1], b_out[i], b_in[i]))
        bm.faces.new((f_out[i], b_out[i], b_out[i + 1], f_out[i + 1]))
        bm.faces.new((b_in[i], f_in[i], f_in[i + 1], b_in[i + 1]))
    bm.faces.new((f_in[0], b_in[0], b_out[0], f_out[0]))
    bm.faces.new((f_out[-1], b_out[-1], b_in[-1], f_in[-1]))

    xf = Matrix.Translation(Vector(center)) @ Matrix.Rotation(rot_z, 4, "Z")
    bmesh.ops.transform(bm, matrix=xf, verts=bm.verts)
    return _finalize_bm(name, bm, mat)


def build():
    _clear_scene()

    m_basalt = _make_pbr_material("Coarse charcoal basalt", (0.273, 0.281, 0.288), 0.87, metallic=0.0, pattern="stone", seed=1.1)
    m_bronze = _make_pbr_material("Aged bronze", (0.167, 0.122, 0.067), 0.27, metallic=0.82, pattern="metal", seed=2.2)
    m_stone = _make_pbr_material("Weathered honey limestone", (0.568, 0.505, 0.412), 0.78, metallic=0.0, pattern="stone", seed=3.3)
    m_copper = _make_pbr_material("Copper verdigris", (0.132, 0.211, 0.183), 0.30, metallic=0.65, pattern="metal", seed=4.4)
    m_water = _make_pbr_material("Dark still water", (0.127, 0.217, 0.241), 0.10, metallic=0.15, pattern="water", seed=5.5)

    # Terraces
    _make_beveled_box("Basalt lower terrace", (0.0, 0.0, 0.25), (20.0, 20.0, 0.50), m_basalt, bevel=0.14, segments=2)
    _make_beveled_box("Limestone upper court", (0.0, 0.0, 0.65), (18.6, 18.6, 0.30), m_stone, bevel=0.08, segments=2)

    # 4 Corner Colonnade Piers (ordered to match node list)
    pier_xy = [(-5.0, -5.0), (-5.0, 5.0), (5.0, -5.0), (5.0, 5.0)]
    for idx, (px, py) in enumerate(pier_xy):
        suf = "" if idx == 0 else f".{idx:03d}"
        _make_beveled_box(f"Pier pedestal{suf}", (px, py, 1.30), (2.40, 2.40, 1.00), m_basalt, bevel=0.12, segments=2)
        _make_beveled_box(f"Pier dressed base{suf}", (px, py, 2.00), (2.00, 2.00, 0.40), m_stone, bevel=0.08, segments=2)
        _make_beveled_box(f"Slender colonnade pier{suf}", (px, py, 8.20), (1.30, 1.30, 12.00), m_stone, bevel=0.22, segments=2)
        _make_beveled_box(f"Pier impost{suf}", (px, py, 14.00), (2.00, 2.00, 0.50), m_stone, bevel=0.10, segments=2)

    # 16 Bronze fluted pier bands (4 per pier)
    band_idx = 0
    for px, py in pier_xy:
        for dx, dy, sx, sy in (
            (0.73, 0.0, 0.08, 0.18),
            (-0.73, 0.0, 0.08, 0.18),
            (0.0, -0.73, 0.18, 0.08),
            (0.0, 0.73, 0.18, 0.08),
        ):
            suf = "" if band_idx == 0 else f".{band_idx:03d}"
            _make_beveled_box(f"Bronze fluted pier band{suf}", (px + dx, py + dy, 8.20), (sx, sy, 11.60), m_bronze, bevel=0.015, segments=1)
            band_idx += 1

    # 4 Vaulted Arches
    arch_specs = [
        ("", (0.0, -5.0, 0.0), 0.0),
        (".001", (-5.0, 0.0, 0.0), math.pi * 0.5),
        (".002", (0.0, 5.0, 0.0), math.pi),
        (".003", (5.0, 0.0, 0.0), -math.pi * 0.5),
    ]
    for suf, ctr, rz in arch_specs:
        _make_spandrel_arch(
            f"Vaulted court arch{suf}",
            ctr,
            rz,
            span_out=11.48,
            span_in=8.80,
            z0=14.00,
            z_spring=14.50,
            z_top=19.70,
            depth=1.28,
            mat=m_stone,
            segs=24,
        )

    # 4 Bronze crown cornices
    for suf, ctr, sz in (
        ("", (0.0, -5.0, 19.60), (11.50, 1.40, 0.50)),
        (".001", (0.0, 5.0, 19.60), (11.50, 1.40, 0.50)),
        (".002", (-5.0, 0.0, 19.60), (1.40, 11.50, 0.50)),
        (".003", (5.0, 0.0, 19.60), (1.40, 11.50, 0.50)),
    ):
        _make_beveled_box(f"Bronze crown cornice{suf}", ctr, sz, m_bronze, bevel=0.10, segments=2)

    # 4 Copper lamp cupolas + Bronze lamp collars
    cupola_prof = [
        (0.85, 19.85),
        (0.80, 20.15),
        (0.56, 20.55),
        (0.56, 21.85),
        (0.85, 22.05),
        (0.85, 22.25),
        (0.45, 22.85),
        (0.05, 23.50),
    ]
    collar_prof = [
        (0.64, 20.50),
        (0.64, 20.70),
    ]
    for idx, (px, py) in enumerate(pier_xy):
        suf = "" if idx == 0 else f".{idx:03d}"
        _make_lathe(f"Copper lamp cupola{suf}", cupola_prof, m_copper, steps=24, location=(px, py, 0.0))
        _make_lathe(f"Bronze lamp collar{suf}", collar_prof, m_bronze, steps=20, location=(px, py, 0.0))

    # Central Tiered Fountain
    bm_foot = bmesh.new()
    foot_steps = 48
    fr_b, fr_m, fr_t = [], [], []
    for k in range(foot_steps):
        ang = 2.0 * math.pi * k / foot_steps
        wave = 0.14 * math.cos(16.0 * ang)
        ca, sa = math.cos(ang), math.sin(ang)
        fr_b.append(bm_foot.verts.new((ca * (5.56 + wave), sa * (5.56 + wave), 0.80)))
        fr_m.append(bm_foot.verts.new((ca * (5.42 + wave), sa * (5.42 + wave), 1.25)))
        fr_t.append(bm_foot.verts.new((ca * (5.16 + wave), sa * (5.16 + wave), 1.60)))
    for k in range(foot_steps):
        kn = (k + 1) % foot_steps
        bm_foot.faces.new((fr_b[k], fr_b[kn], fr_m[kn], fr_m[k]))
        bm_foot.faces.new((fr_m[k], fr_m[kn], fr_t[kn], fr_t[k]))
    pfb = bm_foot.verts.new((0.0, 0.0, 0.80))
    pft = bm_foot.verts.new((0.0, 0.0, 1.60))
    for k in range(foot_steps):
        kn = (k + 1) % foot_steps
        bm_foot.faces.new((pfb, fr_b[kn], fr_b[k]))
        bm_foot.faces.new((fr_t[k], fr_t[kn], pft))
    _finalize_bm("Scalloped fountain foot", bm_foot, m_basalt)

    _make_lathe(
        "Carved lower basin",
        [(4.90, 1.60), (5.35, 1.95), (5.50, 2.40), (5.50, 2.65), (5.10, 2.65), (4.65, 2.25), (3.00, 1.95), (0.50, 1.85)],
        m_stone,
        steps=32,
    )
    _make_lathe(
        "Lower water",
        [(4.85, 2.24), (4.85, 2.26)],
        m_water,
        steps=32,
    )
    _make_lathe(
        "Turned fountain stem",
        [
            (0.85, 1.80),
            (1.10, 2.65),
            (0.78, 3.30),
            (0.62, 4.70),
            (0.75, 5.95),
            (0.55, 7.40),
            (0.60, 8.50),
            (0.42, 10.60),
            (0.45, 11.40),
        ],
        m_stone,
        steps=24,
    )
    _make_lathe(
        "Middle basin",
        [(1.50, 4.70), (2.70, 5.25), (3.30, 5.75), (3.30, 5.95), (3.00, 5.95), (2.75, 5.55), (0.65, 5.45)],
        m_stone,
        steps=32,
    )
    _make_lathe(
        "Middle water",
        [(2.90, 5.63), (2.90, 5.65)],
        m_water,
        steps=32,
    )
    _make_lathe(
        "Upper basin",
        [(1.10, 7.40), (1.95, 7.95), (2.20, 8.35), (2.20, 8.50), (1.95, 8.50), (1.75, 8.15), (0.55, 8.05)],
        m_bronze,
        steps=24,
    )
    _make_lathe(
        "Fountain finial",
        [(0.40, 11.00), (0.75, 11.45), (0.38, 11.95), (0.05, 12.45)],
        m_bronze,
        steps=16,
    )


if __name__ == "__main__":
    build()
