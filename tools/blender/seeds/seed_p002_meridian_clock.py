"""Seed p002: The Meridian Clock Tower (standard, ~54 m).

Warm terracotta and sandstone civic campanile with an arched street loggia,
bevelled corner piers, four recessed circular brass clock dials with arrayed
hour markers and clock hands, arched belfry openings, and a ribbed verdigris
copper pyramidal cupola roof.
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
    add_chamfered_prism,
    add_cylinder,
    add_lathe_profile,
    add_radial_array,
    add_tube_curve,
)


def build():
    clear_scene()

    sandstone = make_pbr_material("WarmSandstone", (0.76, 0.68, 0.56), metallic=0.0, roughness=0.78)
    terracotta = make_pbr_material("TerracottaBrick", (0.62, 0.31, 0.21), metallic=0.0, roughness=0.80)
    verdigris = make_pbr_material("VerdigrisCopper", (0.28, 0.48, 0.43), metallic=0.68, roughness=0.44)
    brass = make_pbr_material("PolishedBrass", (0.76, 0.60, 0.28), metallic=0.90, roughness=0.26)
    dark_iron = make_pbr_material("WroughtIron", (0.14, 0.14, 0.15), metallic=0.80, roughness=0.45)
    clock_glow = make_pbr_material(
        "ClockDialGlow",
        (0.97, 0.92, 0.78),
        metallic=0.0,
        roughness=0.28,
        emission_color=(1.0, 0.88, 0.62),
        emission_strength=1.9,
    )

    # 1. Stepped octagonal sandstone plaza plinth (Z = 0.0 m)
    add_chamfered_prism("CampanilePlinth1", (0, 0, 0.55), 11.4, 11.4, 1.1, sides=8, mat=sandstone, bevel_width=0.16, segments=2, rot_z=math.pi / 8)
    add_chamfered_prism("CampanilePlinth2", (0, 0, 1.45), 10.2, 10.2, 0.9, sides=8, mat=sandstone, bevel_width=0.14, segments=2, rot_z=math.pi / 8)

    # 2. Ground-floor arched stone loggia (Z: 1.8 .. 10.6)
    add_chamfered_prism("LoggiaInnerCore", (0, 0, 6.2), 7.2, 7.2, 9.2, sides=8, mat=terracotta, bevel_width=0.14, segments=2, rot_z=math.pi / 8)
    for sx in (-1, 1):
        for sy in (-1, 1):
            add_cylinder(
                f"LoggiaPier_{sx}_{sy}",
                (sx * 6.8, sy * 6.8, 6.2),
                1.65,
                1.52,
                9.2,
                20,
                sandstone,
            )
    for idx in range(4):
        ang = idx * math.pi * 0.5
        ca, sa = math.cos(ang), math.sin(ang)
        arch = add_arch_opening_frame(
            f"LoggiaArch_{idx}",
            (sa * 7.6, -ca * 7.6, 1.8),
            span=6.0,
            arch_height=8.4,
            depth=1.8,
            thick=0.75,
            mat=sandstone,
            segments=12,
        )
        arch.rotation_euler = (0, 0, ang)

    add_chamfered_prism("LoggiaCornice", (0, 0, 11.1), 10.4, 10.4, 1.1, sides=8, mat=sandstone, bevel_width=0.22, segments=3, rot_z=math.pi / 8)

    # 3. Tall chamfered octagonal terracotta campanile shaft (Z: 11.4 .. 34.5)
    add_chamfered_prism("ShaftBody", (0, 0, 23.0), 7.6, 7.6, 23.4, sides=8, mat=terracotta, bevel_width=0.24, segments=3, rot_z=math.pi / 8)
    # Cylindrical corner sandstone colonnettes
    for sx in (-1, 1):
        for sy in (-1, 1):
            add_cylinder(
                f"CornerPilaster_{sx}_{sy}",
                (sx * 5.65, sy * 5.65, 23.0),
                1.05,
                0.96,
                23.2,
                20,
                sandstone,
            )
    # Recessed narrow lancet arches on the shaft
    for z_lvl in (15.5, 23.8):
        for side in range(4):
            ang = side * math.pi * 0.5
            ca, sa = math.cos(ang), math.sin(ang)
            for u in (-2.0, 2.0):
                px = u * ca + 7.1 * sa
                py = u * sa - 7.1 * ca
                arch = add_arch_opening_frame(
                    f"ShaftLancet_{int(z_lvl)}_{side}_{int(u*10)}",
                    (px, py, z_lvl),
                    span=1.6,
                    arch_height=5.0,
                    depth=0.95,
                    thick=0.35,
                    mat=sandstone,
                    segments=10,
                )
                arch.rotation_euler = (0, 0, ang)

    # Belt cornice beneath the clock chamber
    add_chamfered_prism("ClockChamberSill", (0, 0, 34.8), 8.6, 8.6, 1.1, sides=8, mat=sandstone, bevel_width=0.24, segments=3, rot_z=math.pi / 8)

    # 4. Clock Chamber (Z: 35.2 .. 43.2) with 4 detailed circular brass clock dials
    add_chamfered_prism("ClockChamberCore", (0, 0, 39.2), 7.4, 7.4, 8.2, sides=8, mat=sandstone, bevel_width=0.20, segments=3, rot_z=math.pi / 8)
    for side in range(4):
        ang = side * math.pi * 0.5
        ca, sa = math.cos(ang), math.sin(ang)
        cx = 6.9 * sa
        cy = -6.9 * ca
        cz = 39.2
        # Illuminated circular dial backing
        dial = add_cylinder(f"ClockDial_{side}", (cx, cy, cz), 3.1, 3.1, 0.45, 28, clock_glow, rot=(math.pi * 0.5, 0.0, ang))
        # Moulded brass bezel ring (revolved profile rotated onto face)
        bezel = add_lathe_profile(
            f"ClockBezel_{side}",
            [(2.95, -0.25), (3.45, -0.22), (3.55, 0.05), (3.35, 0.34), (2.98, 0.30), (2.92, 0.08)],
            brass,
            steps=28,
            location=(cx, cy, cz),
        )
        bezel.rotation_euler = (math.pi * 0.5, 0.0, ang)
        # 12 radial brass hour markers + hands
        for h in range(12):
            ha = h * math.pi / 6.0
            mr = 2.45
            lx = math.sin(ha) * mr
            lz = math.cos(ha) * mr
            # Transform (lx, -0.28, lz) around Z by ang
            wx = cx + lx * ca + 0.26 * sa
            wy = cy + lx * sa - 0.26 * ca
            wz = cz + lz
            tick = add_beveled_box(
                f"ClockTick_{side}_{h}",
                (wx, wy, wz),
                (0.16, 0.16, 0.58 if h % 3 == 0 else 0.36),
                dark_iron,
                bevel_width=0.03,
                segments=1,
            )
            tick.rotation_euler = (0.0, ha, ang)
        # Hour and minute hands + central boss
        hub = add_cylinder(f"ClockHub_{side}", (cx + 0.28 * sa, cy - 0.28 * ca, cz), 0.28, 0.22, 0.36, 12, brass, rot=(math.pi * 0.5, 0.0, ang))
        h_hand = add_beveled_box(
            f"ClockHourHand_{side}",
            (cx + 0.34 * sa + 0.42 * ca, cy - 0.34 * ca + 0.42 * sa, cz + 0.55),
            (0.22, 0.14, 1.55),
            dark_iron,
            bevel_width=0.03,
            segments=1,
        )
        h_hand.rotation_euler = (0.0, 0.62, ang)
        m_hand = add_beveled_box(
            f"ClockMinHand_{side}",
            (cx + 0.38 * sa - 0.48 * ca, cy - 0.38 * ca - 0.48 * sa, cz + 0.78),
            (0.16, 0.14, 2.25),
            dark_iron,
            bevel_width=0.02,
            segments=1,
        )
        m_hand.rotation_euler = (0.0, -0.52, ang)

    # Corbelled overhanging octagonal cornice above clock faces
    add_chamfered_prism("UpperCornice1", (0, 0, 43.6), 8.6, 8.6, 0.85, sides=8, mat=sandstone, bevel_width=0.20, segments=2, rot_z=math.pi / 8)
    add_chamfered_prism("UpperCornice2", (0, 0, 44.3), 9.1, 9.1, 0.70, sides=8, mat=sandstone, bevel_width=0.18, segments=2, rot_z=math.pi / 8)

    # 5. Ribbed Verdigris Copper Cupola & Lathe Spire (Z: 44.5 .. 54.4)
    cupola_profile = [
        (6.4, 44.5),
        (6.1, 45.2),
        (5.4, 46.4),
        (4.5, 47.8),
        (3.4, 49.0),
        (2.3, 50.0),
        (1.6, 50.8),
        (1.25, 51.6),
        (1.55, 51.9),
        (1.15, 52.3),
        (0.55, 53.3),
        (0.16, 54.0),
        (0.03, 54.4),
    ]
    add_lathe_profile("CopperCupolaRoof", cupola_profile, verdigris, steps=28)

    # 12 curved standing-seam bronze ribs hugging the copper cupola
    rib = add_tube_curve(
        "CupolaRib",
        [
            (6.45, 0.0, 44.5),
            (5.55, 0.0, 46.4),
            (4.55, 0.0, 47.85),
            (3.42, 0.0, 49.05),
            (1.65, 0.0, 50.8),
        ],
        brass,
        bevel_depth=0.16,
        resolution=6,
        bevel_res=3,
    )
    add_radial_array(rib, 12)

    # Four corner stone pinnacles flanking the copper dome
    for sx in (-1, 1):
        for sy in (-1, 1):
            add_lathe_profile(
                f"CornerPinnacle_{sx}_{sy}",
                [(1.1, 44.4), (0.95, 45.4), (0.72, 46.8), (0.42, 47.7), (0.12, 48.2), (0.02, 48.4)],
                sandstone,
                steps=16,
                location=(sx * 5.6, sy * 5.6, 0.0),
            )

    export_bundle(
        slot_id="p002",
        title="The Meridian Clock Tower",
        note="Terracotta and sandstone civic campanile with arched ground loggia, four illuminated brass clock dials, and ribbed verdigris copper cupola.",
        licence="CC-BY-4.0",
    )


if __name__ == "__main__":
    build()
