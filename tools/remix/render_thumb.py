"""Headless Blender 5.3 Cycles JPEG thumbnail renderer for embedded glTF/GLB assets.

Usage:
    blender -b --factory-startup --disable-autoexec -noaudio --python-exit-code 1 \
      --python tools/remix/render_thumb.py -- IN.gltf OUT.jpg [--width 800] [--height 600] [--samples 32]
"""
import argparse
import math
import pathlib
import sys

import bpy
from mathutils import Vector


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser(description="Render a studio Cycles JPEG thumbnail from a glTF/GLB file.")
    p.add_argument("src", help="Input .gltf or .glb path")
    p.add_argument("dst", help="Output .jpg path")
    p.add_argument("--width", type=int, default=800)
    p.add_argument("--height", type=int, default=600)
    p.add_argument("--samples", type=int, default=32)
    p.add_argument("--azimuth", type=float, default=36.0, help="Camera azimuth angle in degrees")
    p.add_argument("--elevation", type=float, default=22.0, help="Camera elevation angle in degrees")
    return p.parse_args(argv)


def configure_cycles(scene, width: int, height: int, samples: int):
    scene.render.engine = "CYCLES"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.03
    scene.cycles.max_bounces = 6
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 3
    scene.cycles.transmission_bounces = 4
    scene.cycles.transparent_max_bounces = 4
    try:
        scene.cycles.use_denoising = True
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    except Exception:
        pass

    scene.cycles.device = "CPU"
    try:
        addon = bpy.context.preferences.addons.get("cycles")
        if addon is not None:
            prefs = addon.preferences
            for backend in ("METAL", "CUDA", "OPTIX", "HIP"):
                try:
                    prefs.compute_device_type = backend
                    prefs.refresh_devices()
                    found = False
                    for dev in prefs.devices:
                        if dev.type == backend:
                            dev.use = True
                            found = True
                        else:
                            dev.use = False
                    if found:
                        scene.cycles.device = "GPU"
                        break
                except Exception:
                    continue
    except Exception:
        scene.cycles.device = "CPU"

    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = 90
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        try:
            scene.view_settings.look = "None"
        except Exception:
            pass
    scene.view_settings.exposure = 0.0


def setup_world(scene):
    world = bpy.data.worlds.new("StudioThumbWorld")
    scene.world = world
    if not world.use_nodes:
        world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 0.85

    geom = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    neg = nt.nodes.new("ShaderNodeMath")
    neg.operation = "MULTIPLY"
    neg.inputs[1].default_value = -1.0

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.14, 0.17, 0.22, 1.0)
    mid = ramp.color_ramp.elements.new(0.22)
    mid.color = (0.28, 0.34, 0.42, 1.0)
    ramp.color_ramp.elements[1].position = 0.72
    ramp.color_ramp.elements[1].color = (0.46, 0.56, 0.68, 1.0)

    nt.links.new(geom.outputs["Incoming"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], neg.inputs[0])
    nt.links.new(neg.outputs["Value"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def add_sun(name: str, energy: float, rot_deg, angle_deg: float, color):
    ld = bpy.data.lights.new(name=name, type="SUN")
    ld.energy = energy
    ld.angle = math.radians(angle_deg)
    ld.color = color
    lo = bpy.data.objects.new(name, ld)
    lo.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    bpy.context.scene.collection.objects.link(lo)
    return lo


def pose_mid_animation(scene):
    # If the imported glTF has an animation (e.g., sign-language-3d), seek to ~45% into the action
    # so the pose is expressive instead of neutral rest frame 0.
    f_start, f_end = None, None
    for act in bpy.data.actions:
        r0, r1 = act.frame_range
        if r1 > r0 + 1.0:
            f_start = r0 if f_start is None else min(f_start, r0)
            f_end = r1 if f_end is None else max(f_end, r1)
    if f_start is not None and f_end is not None:
        mid_frame = int(round(f_start + 0.45 * (f_end - f_start)))
        scene.frame_set(mid_frame)


def world_mesh_bounds(scene):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    lo = Vector((float("inf"), float("inf"), float("inf")))
    hi = Vector((float("-inf"), float("-inf"), float("-inf")))
    found = False
    for obj in scene.objects:
        if obj.type != "MESH" or obj.hide_render:
            continue
        if any(c.name == "glTF_not_exported" or c.hide_render for c in obj.users_collection):
            continue
        eval_obj = obj.evaluated_get(depsgraph)
        mesh = eval_obj.to_mesh()
        if mesh is not None and len(mesh.vertices) > 0:
            mw = eval_obj.matrix_world
            for v in mesh.vertices:
                p = mw @ v.co
                lo.x = min(lo.x, p.x)
                lo.y = min(lo.y, p.y)
                lo.z = min(lo.z, p.z)
                hi.x = max(hi.x, p.x)
                hi.y = max(hi.y, p.y)
                hi.z = max(hi.z, p.z)
                found = True
        eval_obj.to_mesh_clear()
    if not found:
        return Vector((-0.5, -0.5, 0.0)), Vector((0.5, 0.5, 1.0))
    return lo, hi


def add_ground_plane(lo: Vector, hi: Vector):
    size = hi - lo
    span = max(size.x, size.y, size.z, 0.05)
    cx = 0.5 * (lo.x + hi.x)
    cy = 0.5 * (lo.y + hi.y)
    z = lo.z - span * 0.0015
    bpy.ops.mesh.primitive_plane_add(size=span * 80.0, location=(cx, cy, z))
    plane = bpy.context.active_object
    plane.name = "ThumbGround"

    mat = bpy.data.materials.new("ThumbGroundMat")
    if not mat.use_nodes:
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.16, 0.18, 0.22, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.88
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.18
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    plane.data.materials.append(mat)
    return plane


def frame_camera(scene, lo: Vector, hi: Vector, width: int, height: int, az_deg: float, el_deg: float):
    size = hi - lo
    center = 0.5 * (lo + hi)
    # Slight vertical bias so grounded assets sit comfortably with headroom
    target = Vector((center.x, center.y, lo.z + size.z * 0.48))
    radius = max(size.length * 0.5, 0.02)

    az = math.radians(az_deg)
    el = math.radians(el_deg)
    # Camera direction from target to camera (front-right-above in Blender Z-up)
    view_dir = Vector((
        math.cos(el) * math.sin(az),
        -math.cos(el) * math.cos(az),
        math.sin(el),
    )).normalized()

    world_up = Vector((0.0, 0.0, 1.0))
    right = world_up.cross(view_dir)
    if right.length < 1e-6:
        right = Vector((1.0, 0.0, 0.0))
    right.normalize()
    up = view_dir.cross(right).normalized()

    cd = bpy.data.cameras.new("ThumbCam")
    cd.lens = 50.0
    cd.sensor_width = 36.0
    cd.sensor_fit = "HORIZONTAL"
    aspect = float(width) / float(height)
    fov_x = 2.0 * math.atan((cd.sensor_width * 0.5) / cd.lens)
    fov_y = 2.0 * math.atan(math.tan(fov_x * 0.5) / aspect)
    tan_x = math.tan(fov_x * 0.5)
    tan_y = math.tan(fov_y * 0.5)

    # Project all 8 bounding box corners onto camera basis to solve exact fit distance
    corners = [
        Vector((x, y, z)) - target
        for x in (lo.x, hi.x)
        for y in (lo.y, hi.y)
        for z in (lo.z, hi.z)
    ]
    margin = 1.18
    dist = radius * 1.5
    for c in corners:
        rx = abs(c.dot(right)) * margin
        ry = abs(c.dot(up)) * margin
        rz = c.dot(view_dir)  # closer to camera when positive
        dist = max(dist, rz + rx / tan_x, rz + ry / tan_y)

    cd.clip_start = max(0.001, dist * 0.005)
    cd.clip_end = max(100.0, dist * 20.0 + radius * 10.0)

    co = bpy.data.objects.new("ThumbCam", cd)
    scene.collection.objects.link(co)
    co.location = target + view_dir * dist
    direction = target - co.location
    co.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    scene.camera = co
    return co


def main():
    args = parse_args()
    src = pathlib.Path(args.src).resolve()
    dst = pathlib.Path(args.dst).resolve()
    if not src.is_file():
        sys.exit(f"render_thumb.py: missing input file {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    configure_cycles(scene, args.width, args.height, args.samples)
    setup_world(scene)

    bpy.ops.import_scene.gltf(filepath=str(src))
    # Strip any imported lights/cameras so studio rig controls exposure consistently
    for obj in list(scene.objects):
        if obj.type in ("CAMERA", "LIGHT"):
            bpy.data.objects.remove(obj, do_unlink=True)

    pose_mid_animation(scene)
    lo, hi = world_mesh_bounds(scene)
    add_ground_plane(lo, hi)

    # Scale-invariant 3-point sun rig (identical exposure from 2 cm hardware to 200 m towers)
    add_sun("KeySun", energy=3.2, rot_deg=(48.0, 12.0, -32.0), angle_deg=3.5, color=(1.0, 0.95, 0.88))
    add_sun("FillSun", energy=1.1, rot_deg=(62.0, -18.0, 128.0), angle_deg=18.0, color=(0.82, 0.90, 1.0))
    add_sun("RimSun", energy=0.9, rot_deg=(35.0, 8.0, 165.0), angle_deg=10.0, color=(1.0, 0.96, 0.92))

    frame_camera(scene, lo, hi, args.width, args.height, args.azimuth, args.elevation)

    scene.render.filepath = str(dst)
    bpy.ops.render.render(write_still=True)

    if not dst.is_file() or dst.stat().st_size < 1024:
        sys.exit(f"render_thumb.py: output missing or too small: {dst}")
    hdr = dst.read_bytes()[:2]
    if hdr != b"\xff\xd8":
        sys.exit(f"render_thumb.py: output is not a valid JPEG: {dst}")
    print(f"THUMB_OK {dst} ({dst.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
