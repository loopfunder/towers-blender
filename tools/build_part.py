#!/usr/bin/env python3
"""
Blender builder and embedded glTF 2.0 exporter for towers-blender.

Usage:
  blender --background --factory-startup --disable-autoexec --offline-mode \
    --python-exit-code 1 --python tools/build_part.py -- parts/p004 [--out /path/to/out.gltf]
"""

import base64
import importlib.util
import json
import shutil
import struct
import sys
import tempfile
from pathlib import Path

import bpy

sys.dont_write_bytecode = True


def parse_cli_args():
    argv = sys.argv
    if "--" not in argv:
        raise SystemExit(
            "Usage: blender -b --factory-startup -P tools/build_part.py -- <part_dir> [--out <path>]"
        )
    args = argv[argv.index("--") + 1 :]
    if not args:
        raise SystemExit("Missing <part_dir> argument")
    part_dir = Path(args[0]).resolve()
    out_path = part_dir / "part.gltf"
    if "--out" in args:
        idx = args.index("--out")
        if idx + 1 >= len(args):
            raise SystemExit("Missing value after --out")
        out_path = Path(args[idx + 1]).resolve()
    return part_dir, out_path


def _strip_disallowed_objects():
    for obj in list(bpy.data.objects):
        if obj.type not in {"MESH", "CURVE", "SURFACE", "META", "EMPTY"}:
            bpy.data.objects.remove(obj, do_unlink=True)
    for action in list(bpy.data.actions):
        bpy.data.actions.remove(action)
    for cam in list(bpy.data.cameras):
        bpy.data.cameras.remove(cam)
    for light in list(bpy.data.lights):
        bpy.data.lights.remove(light)


def _glb_bytes_to_embedded_gltf(glb_bytes: bytes) -> str:
    if len(glb_bytes) < 20:
        raise ValueError("GLB output is truncated")
    magic, version, total_len = struct.unpack_from("<III", glb_bytes, 0)
    if magic != 0x46546C67 or version != 2 or total_len != len(glb_bytes):
        raise ValueError("Unexpected GLB header from Blender exporter")

    json_len, json_type = struct.unpack_from("<II", glb_bytes, 12)
    if json_type != 0x4E4F534A:
        raise ValueError("Missing GLB JSON chunk")
    doc = json.loads(glb_bytes[20 : 20 + json_len].decode("utf-8"))

    bin_off = 20 + json_len
    bin_data = b""
    if bin_off + 8 <= len(glb_bytes):
        bin_len, bin_type = struct.unpack_from("<II", glb_bytes, bin_off)
        if bin_type != 0x004E4942:
            raise ValueError("Malformed GLB BIN chunk")
        bin_data = glb_bytes[bin_off + 8 : bin_off + 8 + bin_len]

    for forbidden in ("cameras", "lights", "skins", "animations"):
        doc.pop(forbidden, None)

    if doc.get("buffers"):
        exact_len = int(doc["buffers"][0]["byteLength"])
        raw = bin_data[:exact_len]
        b64 = base64.b64encode(raw).decode("ascii")
        doc["buffers"][0] = {
            "byteLength": exact_len,
            "uri": f"data:application/octet-stream;base64,{b64}",
        }

    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"


def main():
    part_dir, out_path = parse_cli_args()
    build_py = part_dir / "build.py"
    if not build_py.is_file():
        raise FileNotFoundError(f"Missing build.py at {build_py}")

    bpy.ops.wm.read_factory_settings(use_empty=True)

    spec = importlib.util.spec_from_file_location("tower_build", str(build_py))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if not hasattr(mod, "build") or not callable(mod.build):
        raise RuntimeError(f"{build_py} must define a callable build() function")
    mod.build()

    _strip_disallowed_objects()

    tmp_dir = Path(tempfile.mkdtemp(prefix="towers_export_"))
    try:
        tmp_glb = tmp_dir / "part.glb"
        bpy.ops.export_scene.gltf(
            filepath=str(tmp_glb),
            export_format="GLB",
            export_yup=True,
            export_apply=True,
            export_texcoords=True,
            export_normals=True,
            export_materials="EXPORT",
            export_cameras=False,
            export_lights=False,
            export_animations=False,
            export_skins=False,
            export_morph=False,
        )
        gltf_text = _glb_bytes_to_embedded_gltf(tmp_glb.read_bytes())
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(gltf_text, encoding="utf-8")
    size_kb = out_path.stat().st_size / 1024.0
    print(f"Built {part_dir.name} -> {out_path} ({size_kb:.1f} KiB)")


if __name__ == "__main__":
    main()
