"""Render a 2x2 4-view Cycles Gauntlet contact sheet + beauty hero for towers-blender (golden_hour)."""
import json, math, os, pathlib, sys
import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if len(argv) < 2:
    raise SystemExit("Usage: blender --background --python tools/gauntlet_blender.py -- <gltf_path> <out_dir> [preset]")

GLTF_PATH = pathlib.Path(argv[0]).resolve()
OUT_DIR = pathlib.Path(argv[1]).resolve()
PRESET = argv[2] if len(argv) > 2 else "golden_hour"
OUT_DIR.mkdir(parents=True, exist_ok=True)

def configure_cycles(scene, samples=40, res_x=960, res_y=720):
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    gpu_ok = False
    for backend in ("METAL", "CUDA", "OPTIX", "HIP"):
        try:
            prefs.compute_device_type = backend
            prefs.refresh_devices()
            devs = [d for d in prefs.devices if d.type == backend]
            if devs:
                for d in prefs.devices:
                    d.use = (d.type == backend)
                gpu_ok = True
                break
        except Exception:
            pass
    scene.cycles.device = "GPU" if gpu_ok else "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 8
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = 90
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - High Contrast"
    except Exception:
        pass

def setup_preset(scene, cx, cy, minz, maxz, span, preset):
    world = bpy.data.worlds.new("GauntletWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree

    if preset == "golden_hour":
        scene.view_settings.exposure = -1.6
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputWorld")
        bg = nt.nodes.new("ShaderNodeBackground")
        bg.inputs["Strength"].default_value = 0.22
        sky = nt.nodes.new("ShaderNodeTexSky")
        try:
            sky.sky_type = "MULTIPLE_SCATTERING"
        except Exception:
            sky.sky_type = "NISHITA"
        sky.sun_disc = True
        sky.sun_elevation = math.radians(14.0)
        sky.sun_rotation = math.radians(52.0)
        sky.air_density = 1.8
        sky.ozone_density = 2.0
        nt.links.new(sky.outputs["Color"], bg.inputs["Color"])
        nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
        bpy.ops.mesh.primitive_plane_add(size=span * 24, location=(cx, cy, minz - 0.01))
        fl = bpy.context.active_object
        fm = bpy.data.materials.new("Ground")
        fm.use_nodes = True
        fm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.08, 0.085, 0.092, 1.0)
        fm.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.65
        fl.data.materials.append(fm)
    elif preset == "orbital_space":
        scene.view_settings.exposure = -0.15
        nt.nodes["Background"].inputs[0].default_value = (0.002, 0.004, 0.010, 1.0)
        nt.nodes["Background"].inputs[1].default_value = 0.12
        sun_d = bpy.data.lights.new("OrbitalSun", "SUN")
        sun_d.energy = 6.5; sun_d.color = (1.0, 0.97, 0.92); sun_d.angle = math.radians(0.55)
        sun = bpy.data.objects.new("OrbitalSun", sun_d)
        scene.collection.objects.link(sun)
        sun.rotation_euler = (math.radians(52), math.radians(-18), math.radians(38))
        es_d = bpy.data.lights.new("Earthshine", "AREA")
        es_d.energy = 85.0 * (span / 20.0) ** 2; es_d.color = (0.28, 0.56, 1.0); es_d.size = span * 1.4
        es = bpy.data.objects.new("Earthshine", es_d)
        scene.collection.objects.link(es)
        es.location = Vector((cx - span * 1.6, cy + span * 1.4, minz - span * 0.6))
        es.rotation_euler = (Vector((cx, cy, (minz + maxz) * 0.5)) - es.location).to_track_quat("-Z", "Y").to_euler()
    else:
        # studio_dramatic (5:1 key/fill, dark matte slate cyclorama, warm rim)
        scene.view_settings.exposure = -0.35
        nt.nodes["Background"].inputs[0].default_value = (0.045, 0.052, 0.062, 1.0)
        nt.nodes["Background"].inputs[1].default_value = 0.20
        bpy.ops.mesh.primitive_plane_add(size=span * 24, location=(cx, cy, minz - 0.001))
        fl = bpy.context.active_object
        fm = bpy.data.materials.new("SlateStudio")
        fm.use_nodes = True
        bs = fm.node_tree.nodes["Principled BSDF"]
        bs.inputs["Base Color"].default_value = (0.05, 0.056, 0.066, 1.0)
        bs.inputs["Roughness"].default_value = 0.38
        fl.data.materials.append(fm)
        s = max(span, 0.2)
        tgt = Vector((cx, cy, minz + (maxz - minz) * 0.45))
        for name, offset, energy, col, sz in [
            ("Key", (1.6 * s, -1.5 * s, 1.8 * s), 32.0 * s * s, (1.0, 0.92, 0.82), 1.1 * s),
            ("Fill", (-2.0 * s, -0.8 * s, 1.2 * s), 6.5 * s * s, (0.62, 0.78, 1.0), 1.8 * s),
            ("Rim", (-0.9 * s, 2.0 * s, 1.4 * s), 26.0 * s * s, (1.0, 0.86, 0.68), 0.9 * s),
        ]:
            ld = bpy.data.lights.new(name, "AREA")
            ld.energy = energy; ld.color = col; ld.size = sz
            lo = bpy.data.objects.new(name, ld)
            scene.collection.objects.link(lo)
            lo.location = Vector((cx + offset[0], cy + offset[1], minz + offset[2]))
            lo.rotation_euler = (tgt - lo.location).to_track_quat("-Z", "Y").to_euler()

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
bpy.ops.import_scene.gltf(filepath=str(GLTF_PATH))
meshes = [o for o in scene.objects if o.type == "MESH"]
if not meshes:
    raise SystemExit("ERROR: glTF contains no meshes")

xs, ys, zs = [], [], []
for o in meshes:
    for c in o.bound_box:
        w = o.matrix_world @ Vector(c)
        xs.append(w.x); ys.append(w.y); zs.append(w.z)
cx, cy = 0.5 * (min(xs) + max(xs)), 0.5 * (min(ys) + max(ys))
minz, maxz = min(zs), max(zs)
cz = minz + (maxz - minz) * 0.46
span = max(max(xs) - min(xs), max(ys) - min(ys), maxz - minz, 0.1)

configure_cycles(scene, samples=36, res_x=960, res_y=720)
setup_preset(scene, cx, cy, minz, maxz, span, PRESET)

cd = bpy.data.cameras.new("GauntletCam")
cd.lens = 58.0
cd.clip_start = max(0.002, span * 0.01)
cd.clip_end = max(1000.0, span * 100.0)
cam = bpy.data.objects.new("GauntletCam", cd)
scene.collection.objects.link(cam)
scene.camera = cam

dist = span * 1.95
views = [
    ("hero", (cx + dist * 0.68, cy - dist * 0.78, cz + dist * 0.44)),
    ("opposite", (cx - dist * 0.68, cy + dist * 0.78, cz + dist * 0.44)),
    ("side", (cx + dist * 1.05, cy, cz + dist * 0.12)),
    ("top", (cx + dist * 0.08, cy - dist * 0.32, cz + dist * 1.15)),
]
rendered = {}
for vname, loc in views:
    cam.location = Vector(loc)
    cam.rotation_euler = (Vector((cx, cy, cz)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    out_p = OUT_DIR / f"gauntlet-{vname}.jpg"
    scene.render.filepath = str(out_p)
    bpy.ops.render.render(write_still=True)
    rendered[vname] = out_p

# Stitch 2x2 contact sheet + compute objective image telemetry using Blender's built-in image API (zero extra deps!)
imgs = {k: bpy.data.images.load(str(p)) for k, p in rendered.items()}
w, h = imgs["hero"].size
sheet = bpy.data.images.new("GauntletSheet", width=w * 2, height=h * 2, alpha=False)
buf = [0.0] * (w * 2 * h * 2 * 4)

def blit(src, ox, oy):
    px = list(src.pixels)
    for row in range(h):
        si = row * w * 4
        di = ((oy + row) * (w * 2) + ox) * 4
        buf[di:di + w * 4] = px[si:si + w * 4]

# Blender pixels are bottom-up: top-left=hero, top-right=opposite, bottom-left=side, bottom-right=top
blit(imgs["hero"], 0, h)
blit(imgs["opposite"], w, h)
blit(imgs["side"], 0, 0)
blit(imgs["top"], w, 0)
sheet.pixels.foreach_set(buf)
sheet_path = OUT_DIR / "gauntlet-contact.jpg"
sheet.filepath_raw = str(sheet_path)
sheet.file_format = "JPEG"
sheet.save()

# Telemetry on hero frame (dynamic range & clipped-white check)
hpx = list(imgs["hero"].pixels)
n_pix = w * h
lums = []
clipped = 0
for i in range(0, len(hpx), 16):  # sample every 4th pixel for speed
    l = 0.2126 * hpx[i] + 0.7152 * hpx[i + 1] + 0.0722 * hpx[i + 2]
    lums.append(l)
    if l > 0.96:
        clipped += 1
lums.sort()
p05 = lums[int(len(lums) * 0.05)]
p50 = lums[int(len(lums) * 0.50)]
p95 = lums[int(len(lums) * 0.95)]
clip_pct = round(100.0 * clipped / max(1, len(lums)), 2)

telemetry = {
    "preset": PRESET,
    "hero": str(rendered["hero"]),
    "contact_sheet": str(sheet_path),
    "luma_p05": round(p05, 3),
    "luma_p50": round(p50, 3),
    "luma_p95": round(p95, 3),
    "dynamic_range": round(p95 - p05, 3),
    "clipped_white_pct": clip_pct,
    "warnings": [
        *(["Low contrast / flat shading (p95 - p05 < 0.22)"] if (p95 - p05) < 0.22 else []),
        *(["Overexposed highlights (> 8% clipped white)"] if clip_pct > 8.0 else []),
    ],
}
print("GAUNTLET_RENDER_JSON:" + json.dumps(telemetry))
