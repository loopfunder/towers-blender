"""Contributor export helper for City of Towers in Blender (Blender 4.0+ / 5.3 headless).

Exports the current Blender scene (mesh objects only — cameras, lights, armatures, and
animations are stripped) into a self-contained Rung 1 bundle folder `parts/<id>/`:
  - part.gltf  (glTF 2.0 JSON with base64 data URI buffers, zero external URIs)
  - part.json  (title, one-line note, licence CC0-1.0 or CC-BY-4.0, tool and version)

Plot-local coordinates:
  glTF Y up: X and Z in [-14.5, 14.5] m, Y = 0.0 m is the paved plot plinth.
  Blender Z up: X in [-14.5, 14.5] m, Y in [-14.5, 14.5] m, Z = 0.0 m is the ground plinth.
  export_yup=True maps Blender (x, y, z) -> glTF (x, z, -y).
"""
import argparse
import base64
import json
import struct
import sys
import tempfile
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[2]
MAX_BUNDLE_BYTES = 2 * 1024 * 1024
ALLOWED_LICENCES = ("CC0-1.0", "CC-BY-4.0")


def clear_scene():
    """Reset Blender to an empty scene with no default cube, camera, or light."""
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_pbr_material(
    name: str,
    base_color,
    metallic: float = 0.0,
    roughness: float = 0.6,
    emission_color=None,
    emission_strength: float = 0.0,
    alpha: float = 1.0,
):
    """Create a Principled BSDF PBR metallic-roughness material."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf is None:
        bsdf = mat.node_tree.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (*base_color[:3], base_color[3] if len(base_color) > 3 else 1.0)
    bsdf.inputs["Metallic"].default_value = float(metallic)
    bsdf.inputs["Roughness"].default_value = float(roughness)
    if emission_color is not None and emission_strength > 0.0:
        if "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = (*emission_color, 1.0)
        elif "Emission" in bsdf.inputs:
            bsdf.inputs["Emission"].default_value = (*emission_color, 1.0)
        if "Emission Strength" in bsdf.inputs:
            bsdf.inputs["Emission Strength"].default_value = float(emission_strength)
    if alpha < 0.999 and "Alpha" in bsdf.inputs:
        bsdf.inputs["Alpha"].default_value = float(alpha)
        if hasattr(mat, "blend_method"):
            mat.blend_method = "BLEND"
    return mat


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

    return json.dumps(doc, separators=(",", ":"), ensure_ascii=True) + "\n"


def export_bundle(
    slot_id: str,
    title: str,
    note: str,
    licence: str = "CC-BY-4.0",
    out_dir: Path | None = None,
    export_texcoords: bool = True,
):
    if licence not in ALLOWED_LICENCES:
        raise ValueError(f"licence must be one of {ALLOWED_LICENCES}, got {licence!r}")

    _strip_disallowed_objects()

    bundle_dir = Path(out_dir) if out_dir else (ROOT / "parts" / slot_id)
    bundle_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_glb = Path(tmp) / f"{slot_id}.glb"
        bpy.ops.export_scene.gltf(
            filepath=str(tmp_glb),
            export_format="GLB",
            export_yup=True,
            export_apply=True,
            export_materials="EXPORT",
            export_normals=True,
            export_texcoords=export_texcoords,
            export_cameras=False,
            export_lights=False,
            export_animations=False,
            export_skins=False,
            export_morph=False,
        )
        glb_bytes = tmp_glb.read_bytes()

    gltf_text = _glb_bytes_to_embedded_gltf(glb_bytes)
    gltf_path = bundle_dir / "part.gltf"
    gltf_path.write_text(gltf_text, encoding="utf-8")

    meta = {
        "title": title.strip(),
        "note": note.strip(),
        "licence": licence,
        "tool": "Blender",
        "tool_version": ".".join(str(v) for v in bpy.app.version),
    }
    meta_text = json.dumps(meta, indent=2, ensure_ascii=True) + "\n"
    meta_path = bundle_dir / "part.json"
    meta_path.write_text(meta_text, encoding="utf-8")

    total_bytes = gltf_path.stat().st_size + meta_path.stat().st_size
    if total_bytes > MAX_BUNDLE_BYTES:
        raise RuntimeError(
            f"Bundle {slot_id} is {total_bytes} bytes, exceeding the {MAX_BUNDLE_BYTES} byte (2 MiB) cap"
        )
    print(
        f"EXPORTED {slot_id}: part.gltf={gltf_path.stat().st_size} B, "
        f"part.json={meta_path.stat().st_size} B, total={total_bytes} B"
    )
    return bundle_dir


def _parse_cli():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []
    parser = argparse.ArgumentParser(description="Export a Blender scene to a City of Towers bundle.")
    parser.add_argument("--slot", required=True, help="Target plot id, e.g. p004")
    parser.add_argument("--title", required=True, help="One-line title for part.json")
    parser.add_argument("--note", required=True, help="One-line modeling note for part.json")
    parser.add_argument("--licence", default="CC-BY-4.0", choices=ALLOWED_LICENCES)
    parser.add_argument("--out", default=None, help="Optional output directory (defaults to parts/<slot>)")
    parser.add_argument("--texcoords", dest="texcoords", action="store_true", default=True, help="Include UV texture coordinates (default)")
    parser.add_argument("--no-texcoords", dest="texcoords", action="store_false", help="Omit UV texture coordinates")
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = _parse_cli()
    export_bundle(
        slot_id=args.slot,
        title=args.title,
        note=args.note,
        licence=args.licence,
        out_dir=Path(args.out) if args.out else None,
        export_texcoords=args.texcoords,
    )
