"""Headless Blender 5.3 Cycles (Metal GPU) architectural renderer for City of Towers in Blender.

Imports the actual embedded glTF bundles under parts/<id>/part.gltf and renders:
  - shots/parts/<id>.jpg   (960x720 studio architectural portrait per seed tower)
  - shots/world.jpg        (1600x900 wide city hero shot)
  - shots/world-mobile.jpg (800x1000 phone vertical hero shot)
  - shots/city.mp4         (1920x1080, 12.0 s @ 24 fps smooth aerial-to-avenue flyover)

Run headless:
  /opt/homebrew/bin/blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P tools/blender/render_shots.py
"""
import argparse
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[2]
PARTS_DIR = ROOT / "parts"
SHOTS_DIR = ROOT / "shots"
PART_SHOTS_DIR = SHOTS_DIR / "parts"

PLOT_SIZE = 30.0
STREET = 12.0
PITCH = PLOT_SIZE + STREET
COLUMNS = 12
ROWS = 10


def plot_center_gltf(plot_id: str):
    n = int(plot_id[1:])
    col = (n - 1) % COLUMNS
    row = (n - 1) // COLUMNS
    x = (col - (COLUMNS - 1) / 2.0) * PITCH
    z = (row - (ROWS - 1) / 2.0) * PITCH
    return (x, 0.0, z)


def gltf_to_blender(x: float, y: float, z: float):
    # Matches glTF import_scene.gltf orientation: glTF (x, y, z) -> Blender (x, -z, y)
    return (x, -z, y)


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def configure_cycles(scene, width, height, samples=48, file_format="JPEG", quality=92):
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.refresh_devices()
    gpu_found = False
    for dev in prefs.devices:
        if dev.type == "METAL":
            dev.use = True
            gpu_found = True
        else:
            dev.use = False
    scene.cycles.device = "GPU" if gpu_found else "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.025
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 6
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 3

    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = file_format
    if file_format == "JPEG":
        scene.render.image_settings.quality = quality
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = 0.1


def setup_golden_sky(scene, strength=0.95):
    world = bpy.data.worlds.new("TowersSky")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = strength

    # Use Generated Z in [0..1] where 0.50 is the true horizon, 0.50..1.0 is upper sky dome
    geom = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    # Incoming points from camera to sky; -Incoming.Z is sin(elevation) in [-1..+1], 0.0 at horizon
    neg = nt.nodes.new("ShaderNodeMath")
    neg.operation = "MULTIPLY"
    neg.inputs[1].default_value = -1.0

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.95, 0.78, 0.60, 1.0)  # warm golden-peach horizon
    e1 = ramp.color_ramp.elements.new(0.08)
    e1.color = (0.86, 0.80, 0.75, 1.0)
    e2 = ramp.color_ramp.elements.new(0.24)
    e2.color = (0.44, 0.62, 0.82, 1.0)
    ramp.color_ramp.elements[1].position = 0.62
    ramp.color_ramp.elements[1].color = (0.18, 0.34, 0.62, 1.0)  # rich crisp afternoon azure

    nt.links.new(geom.outputs["Incoming"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], neg.inputs[0])
    nt.links.new(neg.outputs["Value"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def setup_studio_sky(scene):
    world = bpy.data.worlds.new("StudioSky")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 0.9
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.91, 0.87, 0.81, 1.0)
    ramp.color_ramp.elements[1].position = 0.65
    ramp.color_ramp.elements[1].color = (0.68, 0.77, 0.88, 1.0)
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def add_sun(name, energy, rot_deg, angle_deg=1.6, color=(1.0, 0.91, 0.78)):
    ld = bpy.data.lights.new(name=name, type="SUN")
    ld.energy = energy
    ld.angle = math.radians(angle_deg)
    ld.color = color
    obj = bpy.data.objects.new(name, ld)
    obj.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    bpy.context.collection.objects.link(obj)
    return obj


def add_area_light(name, location, target, energy, size, color=(0.82, 0.90, 1.0)):
    ld = bpy.data.lights.new(name=name, type="AREA")
    ld.energy = energy
    ld.size = size
    ld.color = color
    obj = bpy.data.objects.new(name, ld)
    obj.location = Vector(location)
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.collection.objects.link(obj)
    return obj


def make_mat(name, color, roughness=0.80, metallic=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    return mat


def make_paver_material():
    mat = bpy.data.materials.new("CityPaverStone")
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Roughness"].default_value = 0.84
    tc = nt.nodes.new("ShaderNodeTexCoord")
    brick = nt.nodes.new("ShaderNodeTexBrick")
    brick.inputs["Color1"].default_value = (0.76, 0.72, 0.65, 1.0)
    brick.inputs["Color2"].default_value = (0.70, 0.66, 0.59, 1.0)
    brick.inputs["Mortar"].default_value = (0.56, 0.52, 0.46, 1.0)
    brick.inputs["Scale"].default_value = 0.45
    brick.inputs["Mortar Size"].default_value = 0.015
    nt.links.new(tc.outputs["Object"], brick.inputs["Vector"])
    nt.links.new(brick.outputs["Color"], bsdf.inputs["Base Color"])
    return mat


def import_part(gltf_path: Path, offset_blender=(0.0, 0.0, 0.0)):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(gltf_path))
    added = [obj for obj in bpy.data.objects if obj not in before]
    roots = [obj for obj in added if obj.parent is None]
    off = Vector(offset_blender)
    for r in roots:
        r.location += off
    bpy.context.view_layer.update()
    return added


def world_bounds(objects):
    mn = Vector((1e9, 1e9, 1e9))
    mx = Vector((-1e9, -1e9, -1e9))
    deps = bpy.context.evaluated_depsgraph_get()
    for obj in objects:
        if obj.type != "MESH":
            continue
        eo = obj.evaluated_get(deps)
        for corner in eo.bound_box:
            w = eo.matrix_world @ Vector(corner)
            mn.x = min(mn.x, w.x)
            mn.y = min(mn.y, w.y)
            mn.z = min(mn.z, w.z)
            mx.x = max(mx.x, w.x)
            mx.y = max(mx.y, w.y)
            mx.z = max(mx.z, w.z)
    return mn, mx


def add_box(name, center_b, size_b, mat):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector(size_b), verts=bm.verts)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = Vector(center_b)
    obj.data.materials.append(mat)
    bpy.context.collection.objects.link(obj)
    return obj


def aim_camera(cam, pos_b, tgt_b):
    cam.location = Vector(pos_b)
    cam.rotation_euler = (Vector(tgt_b) - cam.location).to_track_quat("-Z", "Y").to_euler()


def render_part_shot(part_id: str, gltf_path: Path, out_jpg: Path):
    clear_scene()
    scene = bpy.context.scene
    configure_cycles(scene, 960, 720, samples=48, file_format="JPEG", quality=92)
    setup_studio_sky(scene)

    objs = import_part(gltf_path)
    mn, mx = world_bounds(objs)
    center = (mn + mx) * 0.5
    size = mx - mn

    # Architectural limestone plot pad + surrounding pale stone table
    pad_mat = make_paver_material()
    table_mat = make_mat("StudioTable", (0.83, 0.79, 0.73), roughness=0.88)
    add_box("PlotPad", (0.0, 0.0, -0.35), (30.0, 30.0, 0.70), pad_mat)
    add_box("StudioGround", (0.0, 0.0, -0.85), (420.0, 420.0, 0.40), table_mat)

    cam_data = bpy.data.cameras.new("PartCam")
    cam_data.lens = 42.0
    cam = bpy.data.objects.new("PartCam", cam_data)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam

    dist = max(size.z * 1.55, max(size.x, size.y) * 2.05) + 12.0
    cam_pos = Vector((dist * 0.58, -dist * 0.80, center.z * 0.82 + dist * 0.18))
    aim_camera(cam, cam_pos, Vector((0.0, 0.0, center.z * 0.96)))

    add_sun("KeySun", 4.5, (52, 8, -36), angle_deg=1.8, color=(1.0, 0.92, 0.80))
    add_area_light("SkyFill", (-dist * 0.9, -dist * 0.6, dist * 0.8), center, energy=dist * dist * 18.0, size=dist * 0.7, color=(0.78, 0.88, 1.0))

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(out_jpg)
    bpy.ops.render.render(write_still=True)
    print(f"RENDERED PART SHOT: {out_jpg}")


def build_city_scene(placed_parts):
    clear_scene()
    scene = bpy.context.scene
    setup_golden_sky(scene, strength=0.92)

    paver_mat = make_paver_material()
    avenue_mat = make_mat("AvenueAsphalt", (0.24, 0.25, 0.27), roughness=0.88)
    curb_mat = make_mat("GraniteCurb", (0.62, 0.58, 0.52), roughness=0.78)
    open_pad_mat = make_mat("OpenPlotPad", (0.76, 0.72, 0.65), roughness=0.86)
    outline_mat = make_mat("OpenPlotOutline", (0.44, 0.40, 0.35), roughness=0.76)
    water_mat = make_mat("HarborWater", (0.11, 0.23, 0.33), roughness=0.28, metallic=0.05)
    tree_mat = make_mat("BoulevardTree", (0.18, 0.35, 0.20), roughness=0.80)
    trunk_mat = make_mat("TreeTrunk", (0.24, 0.18, 0.14), roughness=0.88)

    # Broad city deck + distant harbor apron
    grid_w = COLUMNS * PITCH + 24.0
    grid_d = ROWS * PITCH + 24.0
    add_box("CityDeck", (0.0, 0.0, -0.60), (grid_w, grid_d, 1.20), avenue_mat)
    add_box("HarborSea", (0.0, 0.0, -1.60), (2600.0, 2600.0, 0.80), water_mat)

    built_ids = {pid for pid, _ in placed_parts}

    # Lay out the first 40 active city plots as crisp raised limestone plinth pads with curbs
    for n in range(1, 49):
        pid = f"p{n:03d}"
        cx, _, cz = plot_center_gltf(pid)
        bx, by, _ = gltf_to_blender(cx, 0.0, cz)
        if pid in built_ids:
            add_box(f"Pad_{pid}", (bx, by, -0.18), (PLOT_SIZE + 0.8, PLOT_SIZE + 0.8, 0.36), curb_mat)
            add_box(f"PadTop_{pid}", (bx, by, -0.05), (PLOT_SIZE, PLOT_SIZE, 0.10), paver_mat)
        else:
            add_box(f"OpenPad_{pid}", (bx, by, -0.10), (PLOT_SIZE, PLOT_SIZE, 0.20), open_pad_mat)
            # Subtle recessed perimeter framing lines on open plots
            for dx, dy, sx, sy in (
                (0, 14.7, 29.6, 0.35),
                (0, -14.7, 29.6, 0.35),
                (14.7, 0, 0.35, 29.6),
                (-14.7, 0, 0.35, 29.6),
            ):
                add_box(f"Edge_{pid}_{dx}_{dy}", (bx + dx, by + dy, 0.02), (sx, sy, 0.08), outline_mat)

    # Boulevard trees along the avenues framing the built 3x2 district (p001..p003, p013..p015)
    c1 = gltf_to_blender(*plot_center_gltf("p001"))
    c3 = gltf_to_blender(*plot_center_gltf("p003"))
    c13 = gltf_to_blender(*plot_center_gltf("p013"))
    ave_y = (c1[1] + c13[1]) * 0.5
    for k in range(11):
        tx = c1[0] - 20.0 + k * 14.0
        for side_y in (ave_y - 4.4, ave_y + 4.4):
            bm = bmesh.new()
            bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=8, radius1=0.28, radius2=0.20, depth=3.2)
            m = bpy.data.meshes.new(f"Trunk_{k}_{side_y:.1f}")
            bm.to_mesh(m)
            bm.free()
            o = bpy.data.objects.new(m.name, m)
            o.location = Vector((tx, side_y, 1.6))
            o.data.materials.append(trunk_mat)
            bpy.context.collection.objects.link(o)

            bm2 = bmesh.new()
            bmesh.ops.create_icosphere(bm2, subdivisions=2, radius=1.95)
            m2 = bpy.data.meshes.new(f"Crown_{k}_{side_y:.1f}")
            bm2.to_mesh(m2)
            bm2.free()
            o2 = bpy.data.objects.new(m2.name, m2)
            o2.location = Vector((tx, side_y, 4.4))
            o2.scale = (1.0, 1.0, 1.25)
            o2.data.materials.append(tree_mat)
            bpy.context.collection.objects.link(o2)

    # Import all built seed towers at their exact grid plot centers
    for pid, gltf_path in placed_parts:
        cx, _, cz = plot_center_gltf(pid)
        bx, by, bz = gltf_to_blender(cx, 0.0, cz)
        import_part(gltf_path, offset_blender=(bx, by, bz))

    # Warm late-afternoon sun raking diagonally across the 6-tower district
    add_sun("GoldenSun", 4.8, (64, 14, -42), angle_deg=1.4, color=(1.0, 0.89, 0.72))
    return scene


def render_world_and_flyover(placed_parts, skip_video=False):
    scene = build_city_scene(placed_parts)

    # District centroid in Blender coordinates (center of p001, p002, p003, p013, p014, p015)
    pts = [Vector(gltf_to_blender(*plot_center_gltf(pid))) for pid, _ in placed_parts]
    dc = sum(pts, Vector((0, 0, 0))) / len(pts)

    cam_data = bpy.data.cameras.new("CityCam")
    cam_data.clip_end = 3000.0
    cam = bpy.data.objects.new("CityCam", cam_data)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam

    # 1. Wide 1600x900 desktop hero shot (full framing with breathing room around all 6 towers)
    cam_data.lens = 36.0
    configure_cycles(scene, 1600, 900, samples=56, file_format="JPEG", quality=92)
    aim_camera(cam, dc + Vector((118.0, -156.0, 66.0)), dc + Vector((-3.0, 3.0, 26.0)))
    world_jpg = SHOTS_DIR / "world.jpg"
    scene.render.filepath = str(world_jpg)
    bpy.ops.render.render(write_still=True)
    print(f"RENDERED WORLD SHOT: {world_jpg}")

    # 2. Vertical 800x1000 phone hero shot
    cam_data.lens = 35.0
    configure_cycles(scene, 800, 1000, samples=48, file_format="JPEG", quality=90)
    aim_camera(cam, dc + Vector((106.0, -162.0, 60.0)), dc + Vector((-4.0, 4.0, 28.0)))
    mobile_jpg = SHOTS_DIR / "world-mobile.jpg"
    scene.render.filepath = str(mobile_jpg)
    bpy.ops.render.render(write_still=True)
    print(f"RENDERED MOBILE SHOT: {mobile_jpg}")

    if skip_video:
        return

    # 3. 11-second 1920x1080 flyover (264 frames @ 24 fps) encoded via ffmpeg
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        print("SKIPPED city.mp4: ffmpeg not found on PATH")
        return

    fps = 24
    total_frames = 264  # 11.0 seconds
    cam_data.lens = 35.0
    configure_cycles(scene, 1920, 1080, samples=12, file_format="JPEG", quality=90)

    with tempfile.TemporaryDirectory(dir=SHOTS_DIR) as tmp_dir:
        tmp_path = Path(tmp_dir)
        for frame in range(total_frames):
            t = frame / (total_frames - 1)
            s = t * t * (3.0 - 2.0 * t)
            # Sweeping graceful 115-degree arc descending from aerial skyline into avenue vista
            ang = math.radians(-58.0 + s * 112.0)
            radius = 172.0 - s * 42.0 + 12.0 * math.sin(s * math.pi)
            cam_x = dc.x + radius * math.sin(ang)
            cam_y = dc.y - radius * math.cos(ang)
            cam_z = 74.0 - s * 36.0 + 6.0 * math.sin(s * math.pi)

            tgt_x = dc.x - 4.0 + s * 6.0
            tgt_y = dc.y + 4.0 - s * 4.0
            tgt_z = 26.0 + 6.0 * math.sin(s * math.pi)

            aim_camera(cam, (cam_x, cam_y, cam_z), (tgt_x, tgt_y, tgt_z))
            scene.render.filepath = str(tmp_path / f"frame_{frame:04d}.jpg")
            bpy.ops.render.render(write_still=True)

        clip_out = SHOTS_DIR / "city.mp4"
        cmd = [
            ffmpeg_bin,
            "-y",
            "-framerate", str(fps),
            "-i", str(tmp_path / "frame_%04d.jpg"),
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            "-crf", "20",
            "-movflags", "+faststart",
            str(clip_out),
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        print(f"RENDERED CITY FLYOVER: {clip_out} ({total_frames / fps:.1f}s @ 1920x1080)")


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--stills-only", action="store_true")
    parser.add_argument("--video-only", action="store_true")
    args = parser.parse_args(argv)

    SHOTS_DIR.mkdir(parents=True, exist_ok=True)
    PART_SHOTS_DIR.mkdir(parents=True, exist_ok=True)

    placed_parts = []
    for sub in sorted(PARTS_DIR.iterdir()):
        if sub.is_dir() and not sub.name.startswith("."):
            gltf = sub / "part.gltf"
            if gltf.is_file():
                placed_parts.append((sub.name, gltf))

    if not args.video_only:
        for pid, gltf_path in placed_parts:
            render_part_shot(pid, gltf_path, PART_SHOTS_DIR / f"{pid}.jpg")

    render_world_and_flyover(placed_parts, skip_video=args.stills_only)


if __name__ == "__main__":
    main()
