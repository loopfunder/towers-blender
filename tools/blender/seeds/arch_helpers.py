"""Shared architectural Blender modelling helpers for City of Towers seed scripts.

All coordinates are in Blender Z-up plot-local metres:
  X, Y in [-14.5, 14.5] m, Z = 0.0 m is the paved plot plinth.
When exported via export_part.export_bundle() with export_yup=True,
Blender (x, y, z) maps to glTF (x, z, -y) so Z becomes Y-up height.
"""
import math
import bmesh
import bpy
from mathutils import Matrix, Vector


def link_mesh(name, bm, mat, location=(0, 0, 0), rotation=(0, 0, 0)):
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = Vector(location)
    obj.rotation_euler = rotation
    if mat is not None:
        obj.data.materials.append(mat)
    bpy.context.collection.objects.link(obj)
    return obj


def add_beveled_box(name, center, size, mat, bevel_width=0.14, segments=2):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector(size), verts=bm.verts)
    bmesh.ops.bevel(
        bm,
        geom=list(bm.edges),
        offset=bevel_width,
        segments=segments,
        affect="EDGES",
        clamp_overlap=True,
    )
    return link_mesh(name, bm, mat, location=center)


def add_chamfered_prism(name, center, radius_x, radius_y, height, sides, mat, bevel_width=0.12, segments=2, rot_z=0.0):
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=sides,
        radius1=1.0,
        radius2=1.0,
        depth=height,
    )
    bmesh.ops.scale(bm, vec=(radius_x, radius_y, 1.0), verts=bm.verts)
    if bevel_width > 0:
        bmesh.ops.bevel(
            bm,
            geom=list(bm.edges),
            offset=bevel_width,
            segments=segments,
            affect="EDGES",
            clamp_overlap=True,
        )
    return link_mesh(name, bm, mat, location=center, rotation=(0, 0, rot_z))


def add_lathe_profile(name, profile_rz, mat, steps=32, location=(0, 0, 0)):
    """Create a revolved mesh using Blender's Screw modifier from (radius, z) profile points."""
    mesh = bpy.data.meshes.new(f"{name}_profile")
    verts = [(r, 0.0, z) for (r, z) in profile_rz]
    edges = [(i, i + 1) for i in range(len(verts) - 1)]
    mesh.from_pydata(verts, edges, [])
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = Vector(location)
    obj.data.materials.append(mat)
    bpy.context.collection.objects.link(obj)

    mod = obj.modifiers.new(name="Lathe", type="SCREW")
    mod.axis = "Z"
    mod.steps = steps
    mod.render_steps = steps
    mod.use_merge_vertices = True
    mod.merge_threshold = 0.002
    mod.use_normal_calculate = True
    mod.use_smooth_shade = True
    return obj


def add_tube_curve(name, points, mat, bevel_depth=0.18, resolution=4, bevel_res=3, cyclic=False):
    """Create a 3D Bezier/Poly swept structural rib or arch curve with circular bevel."""
    curve_data = bpy.data.curves.new(name=f"{name}_curve", type="CURVE")
    curve_data.dimensions = "3D"
    curve_data.resolution_u = resolution
    curve_data.bevel_depth = bevel_depth
    curve_data.bevel_resolution = bevel_res
    curve_data.use_fill_caps = True

    spline = curve_data.splines.new("BEZIER")
    spline.bezier_points.add(len(points) - 1)
    for i, pt in enumerate(points):
        bp = spline.bezier_points[i]
        bp.co = Vector(pt)
        bp.handle_left_type = "AUTO"
        bp.handle_right_type = "AUTO"
    spline.use_cyclic_u = cyclic

    obj = bpy.data.objects.new(name, curve_data)
    obj.data.materials.append(mat)
    bpy.context.collection.objects.link(obj)
    return obj


def add_radial_array(obj, count, center=(0, 0, 0)):
    """Add a circular Array modifier around Z using an Empty offset object.
    Applies object location/rotation into geometry data first so the Array offset
    rotates purely around `center` without drifting along the object's local origin.
    """
    if obj.type == "MESH" and (obj.location.length > 1e-6 or any(abs(a) > 1e-6 for a in obj.rotation_euler)):
        mat = obj.matrix_basis.copy()
        obj.data.transform(mat)
        obj.location = Vector(center)
        obj.rotation_euler = (0.0, 0.0, 0.0)
        obj.scale = (1.0, 1.0, 1.0)
        obj.data.update()
    elif obj.type == "CURVE" and obj.location.length > 1e-6:
        offset = obj.location - Vector(center)
        for sp in obj.data.splines:
            for bp in sp.bezier_points:
                bp.co += offset
                bp.handle_left += offset
                bp.handle_right += offset
        obj.location = Vector(center)

    empty = bpy.data.objects.new(f"{obj.name}_Axis", None)
    empty.location = Vector(center)
    empty.rotation_euler = (0.0, 0.0, 2.0 * math.pi / count)
    bpy.context.collection.objects.link(empty)

    mod = obj.modifiers.new(name="RadialArray", type="ARRAY")
    mod.count = count
    mod.use_relative_offset = False
    mod.use_object_offset = True
    mod.offset_object = empty
    return empty


def add_arch_opening_frame(name, center, span, arch_height, depth, thick, mat, segments=10):
    """Create a semicircular moulded arch frame (two piers + curved voussoir arch) in the X-Z plane."""
    bm = bmesh.new()
    half = span * 0.5
    spring_z = max(0.2, arch_height - half)
    # Build arch ring as extruded U-profile along the semicircular path
    ring_pts = []
    # Left pier bottom -> spring
    ring_pts.append((-half, 0.0))
    ring_pts.append((-half, spring_z))
    for i in range(1, segments):
        ang = math.pi - (math.pi * i / segments)
        ring_pts.append((math.cos(ang) * half, spring_z + math.sin(ang) * half))
    ring_pts.append((half, spring_z))
    ring_pts.append((half, 0.0))

    outer_pts = []
    outer_pts.append((-(half + thick), 0.0))
    outer_pts.append((-(half + thick), spring_z))
    for i in range(1, segments):
        ang = math.pi - (math.pi * i / segments)
        outer_pts.append((math.cos(ang) * (half + thick), spring_z + math.sin(ang) * (half + thick)))
    outer_pts.append((half + thick, spring_z))
    outer_pts.append((half + thick, 0.0))

    n = len(ring_pts)
    hy = depth * 0.5
    front_in = [bm.verts.new((x, -hy, z)) for (x, z) in ring_pts]
    front_out = [bm.verts.new((x, -hy, z)) for (x, z) in outer_pts]
    back_in = [bm.verts.new((x, hy, z)) for (x, z) in ring_pts]
    back_out = [bm.verts.new((x, hy, z)) for (x, z) in outer_pts]

    for i in range(n - 1):
        bm.faces.new((front_in[i], front_out[i], front_out[i + 1], front_in[i + 1]))
        bm.faces.new((back_in[i + 1], back_out[i + 1], back_out[i], back_in[i]))
        bm.faces.new((front_out[i], back_out[i], back_out[i + 1], front_out[i + 1]))
        bm.faces.new((back_in[i], front_in[i], front_in[i + 1], back_in[i + 1]))
    # Bottom caps
    bm.faces.new((front_in[0], back_in[0], back_out[0], front_out[0]))
    bm.faces.new((front_out[-1], back_out[-1], back_in[-1], front_in[-1]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return link_mesh(name, bm, mat, location=center)


def add_cylinder(name, center, r1, r2, height, segments, mat, rot=(0, 0, 0)):
    bm = bmesh.new()
    bmesh.ops.create_cone(
        bm,
        cap_ends=True,
        cap_tris=False,
        segments=segments,
        radius1=r1,
        radius2=r2,
        depth=height,
    )
    return link_mesh(name, bm, mat, location=center, rotation=rot)
