"""Seed p014: The Observatory Dome (starter, ~32 m).

Rusticated cylindrical stone observatory crowned by a ribbed patinated copper
hemisphere dome with an open arched slit shutter, a projecting lathe-turned
brass telescope barrel, arched viewing windows, and a sweeping curved exterior stair.
"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from export_part import clear_scene, export_bundle, make_pbr_material
from arch_helpers import (
    add_arch_opening_frame,
    add_beveled_box,
    add_cylinder,
    add_lathe_profile,
    add_radial_array,
    add_tube_curve,
)


def build():
    clear_scene()

    ashlar = make_pbr_material("ObservatoryAshlar", (0.74, 0.71, 0.65), metallic=0.0, roughness=0.80)
    trim_stone = make_pbr_material("ObservatoryTrim", (0.84, 0.80, 0.73), metallic=0.0, roughness=0.72)
    copper = make_pbr_material("DomePatinaCopper", (0.25, 0.45, 0.40), metallic=0.74, roughness=0.40)
    brass = make_pbr_material("TelescopeBrass", (0.78, 0.61, 0.27), metallic=0.92, roughness=0.24)
    iron = make_pbr_material("ShutterIron", (0.17, 0.18, 0.20), metallic=0.82, roughness=0.44)
    warm_glass = make_pbr_material(
        "ObservatoryWarmGlow",
        (0.95, 0.85, 0.62),
        metallic=0.0,
        roughness=0.22,
        emission_color=(1.0, 0.82, 0.46),
        emission_strength=1.8,
    )

    # 1. Broad circular stepped granite/ashlar plinth (Z = 0.0 m)
    add_lathe_profile(
        "ObservatoryPlinth",
        [(13.2, 0.0), (13.2, 1.0), (12.4, 1.15), (12.4, 2.2), (11.5, 2.35), (11.2, 3.0)],
        trim_stone,
        steps=28,
    )

    # 2. Cylindrical rusticated observatory drum (Z: 2.8 .. 19.8)
    add_lathe_profile(
        "ObservatoryDrum",
        [
            (10.8, 2.8),
            (10.8, 6.2),
            (10.45, 6.4),
            (10.45, 10.6),
            (10.7, 10.8),
            (10.45, 11.2),
            (10.45, 18.2),
            (11.35, 19.0),
            (11.55, 19.6),
            (10.2, 19.8),
        ],
        ashlar,
        steps=32,
    )

    # 12 radially arrayed fluted pilasters around the drum
    pil = add_cylinder("DrumPilaster", (10.55, 0.0, 11.2), 0.48, 0.44, 15.8, 10, trim_stone)
    add_radial_array(pil, 12)

    # 4 arched illuminated gallery windows at mid-height
    for i in range(4):
        ang = i * math.pi * 0.5 + math.pi * 0.25
        ca, sa = math.cos(ang), math.sin(ang)
        wx, wy = 10.65 * sa, -10.65 * ca
        arch = add_arch_opening_frame(
            f"GalleryArch_{i}",
            (wx, wy, 11.6),
            span=2.8,
            arch_height=5.2,
            depth=1.1,
            thick=0.45,
            mat=trim_stone,
            segments=10,
        )
        arch.rotation_euler = (0, 0, ang)
        pane = add_beveled_box(
            f"GalleryPane_{i}",
            (10.2 * sa, -10.2 * ca, 14.0),
            (2.5, 0.4, 4.2),
            warm_glass,
            bevel_width=0.05,
            segments=1,
        )
        pane.rotation_euler = (0, 0, ang)

    # Sweeping curved stone exterior access stairway wrapping 75 degrees around base (seated cleanly at Z = 0.0 m)
    for s in range(12):
        frac = s / 11.0
        ang = -0.75 + frac * 1.35
        r_mid = 11.8
        sx = math.sin(ang) * r_mid
        sy = -math.cos(ang) * r_mid
        sz = 0.45 + frac * 4.4
        step = add_beveled_box(
            f"CurvedStep_{s}",
            (sx, sy, sz * 0.5),
            (2.3, 2.1, sz),
            trim_stone,
            bevel_width=0.06,
            segments=1,
        )
        step.rotation_euler = (0, 0, ang)

    # Curved bronze stair handrail + vertical stanchions connecting cleanly to steps
    rail_pts = []
    for s in range(10):
        frac = s / 9.0
        ang = -0.75 + frac * 1.35
        r_out = 12.45
        sz = 0.45 + frac * 4.4
        rx, ry = math.sin(ang) * r_out, -math.cos(ang) * r_out
        rail_pts.append((rx, ry, sz + 1.05))
        add_cylinder(f"StairPost_{s}", (rx, ry, sz + 0.45), 0.09, 0.09, 1.35, 8, brass)
    add_tube_curve("StairHandrail", rail_pts, brass, bevel_depth=0.12, resolution=6, bevel_res=2)

    # 3. Rotating brass ring gear track at top of drum (Z = 19.9 m)
    add_lathe_profile(
        "DomeTrackRing",
        [(9.8, 19.6), (10.55, 19.6), (10.55, 20.4), (9.8, 20.4)],
        iron,
        steps=32,
    )

    # 4. Hemispherical Copper Observatory Dome (Z: 20.2 .. 30.8)
    dome_pts = []
    R = 10.1
    for i in range(13):
        phi = (math.pi * 0.49) * (i / 12.0)
        dome_pts.append((R * math.cos(phi), 20.2 + R * math.sin(phi)))
    add_lathe_profile("ObservatoryCopperDome", dome_pts, copper, steps=26)

    # 12 curved standing-seam bronze dome ribs
    rib_pts = [
        (10.22 * math.cos(phi), 0.0, 20.2 + 10.22 * math.sin(phi))
        for phi in (0.0, 0.32, 0.65, 0.98, 1.30, 1.52)
    ]
    rib = add_tube_curve("DomeRib", rib_pts, iron, bevel_depth=0.14, resolution=6, bevel_res=2)
    add_radial_array(rib, 12)

    # Twin arched slit shutter rails arching across the front-top of the dome
    for side_x in (-1.65, 1.65):
        slit_pts = [
            (side_x, -10.3 * math.cos(phi), 20.2 + 10.3 * math.sin(phi))
            for phi in (0.05, 0.42, 0.80, 1.18, 1.48)
        ]
        add_tube_curve(f"ShutterArch_{int(side_x*10)}", slit_pts, brass, bevel_depth=0.22, resolution=6, bevel_res=3)

    # Recessed dark slit throat + warm interior dome light glow
    add_cylinder("DomeInteriorGlow", (0.0, -5.2, 24.8), 1.4, 1.2, 4.0, 16, warm_glass, rot=(math.radians(52), 0, 0))

    # 5. Projecting Lathe-Turned Brass Refractor Telescope Barrel emerging at 48 deg elevation
    tele = add_lathe_profile(
        "RefractorTelescope",
        [
            (0.95, 0.0),
            (0.95, 2.0),
            (0.88, 2.1),
            (0.84, 5.8),
            (1.02, 6.0),
            (1.02, 6.45),
            (0.82, 6.55),
            (0.80, 9.6),
            (0.98, 9.8),
            (0.96, 10.9),
            (0.76, 10.9),
        ],
        brass,
        steps=24,
        location=(0.0, -2.5, 22.8),
    )
    tele.rotation_euler = (math.radians(46), 0.0, 0.0)

    # Top dome cupola finial / meridian vane
    add_lathe_profile(
        "DomeFinial",
        [(0.7, 30.0), (0.55, 30.7), (0.28, 31.4), (0.05, 32.1)],
        brass,
        steps=16,
    )

    export_bundle(
        slot_id="p014",
        title="The Observatory Dome",
        note="Cylindrical ashlar stone observatory with curved exterior access stair, ribbed copper hemisphere dome, shutter rails, and brass telescope.",
        licence="CC-BY-4.0",
    )


if __name__ == "__main__":
    build()
