"""Seed p001: The Beacon Spire (showcase, ~76 m).

Art Deco limestone setback skyscraper with chamfered corner piers, grand arched base
colonnade, arrayed bronze facade fins, recessed smoked-glass curtain bays, stepped
crown setbacks, and a lathe-turned bronze-and-glass lantern spire with warm core.
"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import bpy
from export_part import clear_scene, export_bundle, make_pbr_material
from arch_helpers import (
    add_arch_opening_frame,
    add_beveled_box,
    add_chamfered_prism,
    add_cylinder,
    add_lathe_profile,
    add_radial_array,
    add_tube_curve,
)


def build():
    clear_scene()

    limestone = make_pbr_material("LimestoneFacade", (0.79, 0.75, 0.67), metallic=0.0, roughness=0.76)
    warm_stone = make_pbr_material("LimestoneTrim", (0.86, 0.82, 0.73), metallic=0.0, roughness=0.68)
    bronze = make_pbr_material("ArchitecturalBronze", (0.58, 0.45, 0.25), metallic=0.88, roughness=0.34)
    dark_bronze = make_pbr_material("DarkBronzeFrame", (0.18, 0.16, 0.14), metallic=0.82, roughness=0.38)
    glass = make_pbr_material("SmokedCurtainGlass", (0.12, 0.19, 0.25), metallic=0.18, roughness=0.10)
    lantern_glow = make_pbr_material(
        "BeaconLanternGlow",
        (0.98, 0.82, 0.48),
        metallic=0.0,
        roughness=0.22,
        emission_color=(1.0, 0.78, 0.36),
        emission_strength=3.2,
    )

    # 1. Stepped grand limestone plinth (seated cleanly at Z = 0.0 m)
    add_beveled_box("PlinthStep1", (0, 0, 0.6), (25.6, 25.6, 1.2), limestone, bevel_width=0.18, segments=2)
    add_beveled_box("PlinthStep2", (0, 0, 1.5), (23.6, 23.6, 1.0), warm_stone, bevel_width=0.14, segments=2)

    # 2. Podium base with chamfered corners and recessed glazing (Z: 1.8 .. 14.5)
    add_chamfered_prism("PodiumCore", (0, 0, 8.2), 10.6, 10.6, 13.0, sides=8, mat=glass, bevel_width=0.08, segments=1, rot_z=math.pi / 8)
    # Four bold corner limestone piers framing the podium
    for sx in (-1, 1):
        for sy in (-1, 1):
            add_beveled_box(
                f"PodiumCornerPier_{sx}_{sy}",
                (sx * 9.0, sy * 9.0, 8.2),
                (4.6, 4.6, 13.2),
                limestone,
                bevel_width=0.28,
                segments=3,
            )
            # Fluted bronze corner pilaster inset
            add_cylinder(
                f"PodiumCornerColumn_{sx}_{sy}",
                (sx * 10.9, sy * 10.9, 8.2),
                0.62,
                0.56,
                13.0,
                24,
                bronze,
            )
            # Decorative turned stone urn finial at podium setback corners
            add_lathe_profile(
                f"PodiumCornerUrn_{sx}_{sy}",
                [(1.2, 15.2), (1.0, 15.8), (1.35, 16.8), (1.1, 17.8), (0.55, 18.6), (0.15, 19.2), (0.02, 19.4)],
                warm_stone,
                steps=24,
                location=(sx * 9.8, sy * 9.8, 0.0),
            )

    # Grand arched entryways on all 4 facades
    for idx in range(4):
        ang = idx * math.pi * 0.5
        ca, sa = math.cos(ang), math.sin(ang)
        arch = add_arch_opening_frame(
            f"GrandEntryArch_{idx}",
            (sa * 10.4, -ca * 10.4, 1.8),
            span=6.6,
            arch_height=10.6,
            depth=1.6,
            thick=0.85,
            mat=warm_stone,
            segments=12,
        )
        arch.rotation_euler = (0.0, 0.0, ang)

    # Podium cornice belt (bevelled octagonal cornice)
    add_beveled_box("PodiumCornice", (0, 0, 15.0), (23.2, 23.2, 1.3), warm_stone, bevel_width=0.25, segments=3)

    # 3. Main shaft (Z: 15.2 .. 42.0) — chamfered octagonal glass core + vertical fluted stone & bronze ribs
    add_chamfered_prism("MainShaftGlass", (0, 0, 28.6), 9.4, 9.4, 27.4, sides=8, mat=glass, bevel_width=0.14, segments=2, rot_z=math.pi / 8)

    # Four chamfered corner limestone piers + fluted bronze shafts running up the main shaft
    for sx in (-1, 1):
        for sy in (-1, 1):
            add_chamfered_prism(
                f"ShaftCorner_{sx}_{sy}",
                (sx * 7.6, sy * 7.6, 28.8),
                2.55,
                2.55,
                27.8,
                sides=8,
                mat=limestone,
                bevel_width=0.22,
                segments=3,
                rot_z=math.pi / 8,
            )
            add_cylinder(
                f"ShaftCornerFlute_{sx}_{sy}",
                (sx * 9.0, sy * 9.0, 28.8),
                0.48,
                0.44,
                27.2,
                20,
                bronze,
            )

    # Arrayed vertical bronze facade fins + arched spandrel hoods on all 4 sides of main shaft
    for side in range(4):
        ang = side * math.pi * 0.5
        ca, sa = math.cos(ang), math.sin(ang)
        for k in range(-2, 3):
            u = k * 2.15
            px = u * ca + 8.75 * sa
            py = u * sa - 8.75 * ca
            fin = add_cylinder(
                f"ShaftBronzeFin_{side}_{k+2}",
                (px, py, 28.8),
                0.34,
                0.30,
                27.2,
                16,
                bronze,
            )
        for z_arch in (20.8, 27.4, 34.0):
            sp = add_arch_opening_frame(
                f"ShaftSpandrelArch_{side}_{int(z_arch)}",
                (8.75 * sa, -8.75 * ca, z_arch),
                span=4.4,
                arch_height=3.6,
                depth=0.95,
                thick=0.45,
                mat=warm_stone,
                segments=12,
            )
            sp.rotation_euler = (0, 0, ang)

    # Horizontal Art Deco spandrel trim rings on main shaft
    for z in (21.5, 28.0, 34.5, 41.2):
        add_chamfered_prism(f"ShaftBand_{int(z)}", (0, 0, z), 10.6, 10.6, 0.78, sides=8, mat=dark_bronze, bevel_width=0.14, segments=2, rot_z=math.pi / 8)

    # 4. Mid Setback Tier (Z: 41.5 .. 55.5)
    add_beveled_box("MidTierGlass", (0, 0, 48.5), (12.8, 12.8, 14.2), glass, bevel_width=0.10, segments=2)
    for sx in (-1, 1):
        for sy in (-1, 1):
            add_beveled_box(
                f"MidCorner_{sx}_{sy}",
                (sx * 5.6, sy * 5.6, 48.8),
                (3.0, 3.0, 14.6),
                limestone,
                bevel_width=0.28,
                segments=3,
            )
            # Swept curved stone buttress scroll connecting main shaft shoulder to mid tier
            add_tube_curve(
                f"MidScrollButtress_{sx}_{sy}",
                [
                    (sx * 8.4, sy * 8.4, 41.0),
                    (sx * 7.6, sy * 7.6, 44.5),
                    (sx * 6.4, sy * 6.4, 47.0),
                    (sx * 5.6, sy * 5.6, 49.0),
                ],
                warm_stone,
                bevel_depth=0.48,
                resolution=6,
                bevel_res=4,
            )

    # Mid tier bronze fins (3 per face)
    for side in range(4):
        ang = side * math.pi * 0.5
        ca, sa = math.cos(ang), math.sin(ang)
        for k in (-1, 0, 1):
            u = k * 2.1
            px = u * ca + 6.55 * sa
            py = u * sa - 6.55 * ca
            fin = add_beveled_box(
                f"MidFin_{side}_{k+1}",
                (px, py, 48.6),
                (0.38, 0.78, 14.0),
                bronze,
                bevel_width=0.07,
                segments=2,
            )
            fin.rotation_euler = (0, 0, ang)

    add_beveled_box("MidCrownBelt", (0, 0, 55.8), (15.0, 15.0, 1.0), warm_stone, bevel_width=0.22, segments=3)

    # 5. Upper Lantern Crown (Z: 56.0 .. 65.5) — octagonal glowing lantern room with curved bronze ribs
    add_lathe_profile(
        "CrownBaseCollar",
        [(7.2, 55.6), (6.8, 56.4), (5.8, 57.2), (5.2, 58.0), (4.8, 58.2)],
        warm_stone,
        steps=24,
    )
    # Glowing lantern drum core
    add_cylinder("LanternCore", (0, 0, 61.5), 4.2, 3.8, 7.6, 24, lantern_glow)
    # Curved bronze ribs arching over the lantern crown (radial array of 16 swept curves)
    rib_pts = [
        (5.5, 0.0, 56.4),
        (5.3, 0.0, 59.8),
        (4.5, 0.0, 63.2),
        (2.8, 0.0, 65.8),
        (0.9, 0.0, 67.2),
    ]
    rib = add_tube_curve("CrownBronzeRib", rib_pts, bronze, bevel_depth=0.24, resolution=10, bevel_res=4)
    add_radial_array(rib, 16)

    # Horizontal bronze lantern rings
    for z, r in ((58.2, 4.9), (61.2, 4.65), (64.2, 4.1)):
        add_lathe_profile(
            f"LanternRing_{int(z)}",
            [(r - 0.35, z - 0.18), (r + 0.18, z - 0.18), (r + 0.24, z), (r + 0.18, z + 0.18), (r - 0.35, z + 0.18)],
            dark_bronze,
            steps=32,
        )

    # 6. Lathe-turned Art Deco Spire (Z: 65.0 .. 76.0)
    spire_profile = [
        (3.4, 64.8),
        (3.1, 65.6),
        (2.3, 66.5),
        (1.65, 67.6),
        (1.35, 68.4),
        (1.55, 68.7),
        (1.25, 69.1),
        (0.92, 70.6),
        (0.65, 72.4),
        (0.42, 74.0),
        (0.18, 75.5),
        (0.03, 76.0),
    ]
    add_lathe_profile("BeaconSpireFinial", spire_profile, bronze, steps=36)

    # Glowing top beacon orb at 71.2 m
    add_lathe_profile(
        "SpireBeaconOrb",
        [(0.60, 70.2), (0.98, 70.7), (1.06, 71.1), (0.98, 71.5), (0.60, 72.0)],
        lantern_glow,
        steps=20,
    )

    export_bundle(
        slot_id="p001",
        title="The Beacon Spire",
        note="Art Deco limestone setback tower with arched base portals, arrayed bronze fins, swept crown ribs, and lathe-turned glowing lantern spire.",
        licence="CC-BY-4.0",
    )


if __name__ == "__main__":
    build()
