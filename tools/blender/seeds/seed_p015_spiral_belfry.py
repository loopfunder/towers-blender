"""Seed p015: The Spiral Belfry (showcase, ~68 m).

Sculptural civic bell tower braced by eight sweeping helical stone-and-bronze buttress
ribs climbing from a terraced stone plinth to an open eight-arch belfry chamber housing
five lathe-turned bronze bells suspended beneath an openwork spire crown.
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

    limestone = make_pbr_material("BelfryLimestone", (0.81, 0.77, 0.70), metallic=0.0, roughness=0.76)
    warm_stone = make_pbr_material("BelfryCarvedStone", (0.88, 0.83, 0.75), metallic=0.0, roughness=0.68)
    bronze = make_pbr_material("CastBellBronze", (0.64, 0.49, 0.25), metallic=0.90, roughness=0.30)
    dark_bronze = make_pbr_material("AgedTowerBronze", (0.22, 0.19, 0.16), metallic=0.84, roughness=0.40)
    verdigris = make_pbr_material("BelfryVerdigris", (0.29, 0.50, 0.44), metallic=0.70, roughness=0.42)
    belfry_glow = make_pbr_material(
        "BelfryLanternGlow",
        (1.0, 0.86, 0.54),
        metallic=0.0,
        roughness=0.22,
        emission_color=(1.0, 0.78, 0.38),
        emission_strength=2.8,
    )

    # 1. Stepped octagonal civic plinth (Z = 0.0 m)
    add_lathe_profile(
        "BelfryOctPlinth",
        [
            (13.8, 0.0),
            (13.8, 1.0),
            (12.8, 1.2),
            (12.8, 2.2),
            (11.6, 2.4),
            (11.2, 3.2),
            (0.0, 3.2),
        ],
        limestone,
        steps=16,
    )

    # 2. Central tapered cylindrical stone tower core (Z: 2.8 .. 44.5)
    add_lathe_profile(
        "BelfryCoreShaft",
        [
            (8.6, 2.8),
            (8.2, 12.0),
            (7.5, 22.0),
            (6.8, 32.0),
            (6.4, 41.0),
            (7.6, 42.6),
            (8.2, 43.8),
            (6.6, 44.2),
        ],
        limestone,
        steps=24,
    )

    # Four arched stone base portals around the plinth
    for i in range(4):
        ang = i * math.pi * 0.5
        ca, sa = math.cos(ang), math.sin(ang)
        arch = add_arch_opening_frame(
            f"BasePortal_{i}",
            (sa * 9.0, -ca * 9.0, 2.8),
            span=4.2,
            arch_height=8.4,
            depth=2.0,
            thick=0.72,
            mat=warm_stone,
            segments=12,
        )
        arch.rotation_euler = (0, 0, ang)

    # 3. Eight sweeping helical stone-and-bronze buttress ribs spiralling 90 deg up the shaft
    helix_pts = []
    for k in range(10):
        t = k / 9.0
        z = 2.6 + t * 41.2
        r = 10.6 - t * 3.6 + 0.45 * math.sin(t * math.pi)
        ang = t * math.pi * 0.52
        helix_pts.append((r * math.cos(ang), r * math.sin(ang), z))
    helix_stone = add_tube_curve("HelicalStoneRib", helix_pts, warm_stone, bevel_depth=0.58, resolution=8, bevel_res=3)
    add_radial_array(helix_stone, 8)

    # Counter-helical bronze lacing ribs
    counter_pts = []
    for k in range(10):
        t = k / 9.0
        z = 3.0 + t * 40.6
        r = 10.1 - t * 3.4
        ang = -t * math.pi * 0.45
        counter_pts.append((r * math.cos(ang), r * math.sin(ang), z))
    counter_bronze = add_tube_curve("CounterHelixBronze", counter_pts, dark_bronze, bevel_depth=0.22, resolution=6, bevel_res=2)
    add_radial_array(counter_bronze, 8)

    # Horizontal carved stone ring galleries along the shaft
    for z, r in ((12.5, 9.6), (22.5, 8.85), (32.5, 8.05), (43.4, 8.4)):
        add_lathe_profile(
            f"ShaftGalleryRing_{int(z)}",
            [(r - 0.8, z - 0.45), (r + 0.25, z - 0.35), (r + 0.35, z), (r + 0.25, z + 0.35), (r - 0.8, z + 0.45)],
            warm_stone,
            steps=24,
        )

    # 4. Open Arched Belfry Chamber (Z: 43.6 .. 55.6)
    # 8 paired perimeter stone columns + upper ring cornice
    col = add_cylinder("BelfryColumn", (6.5, 0.0, 49.4), 0.56, 0.52, 11.6, 14, warm_stone)
    add_radial_array(col, 8)

    # Curved arches bridging between each adjacent pair of belfry columns
    step_ang = 2.0 * math.pi / 8.0
    arch_pts = []
    for k in range(7):
        t = k / 6.0
        a = t * step_ang
        z = 52.2 + 2.5 * math.sin(t * math.pi)
        arch_pts.append((6.5 * math.cos(a), 6.5 * math.sin(a), z))
    belfry_arch = add_tube_curve("BelfryTopArch", arch_pts, warm_stone, bevel_depth=0.45, resolution=6, bevel_res=3)
    add_radial_array(belfry_arch, 8)

    # Upper belfry entablature cornice
    add_lathe_profile(
        "BelfryEntablature",
        [(5.2, 54.6), (7.5, 54.8), (7.8, 55.5), (7.4, 56.2), (5.6, 56.4), (0.0, 56.2)],
        warm_stone,
        steps=24,
    )

    # Central glowing lantern shaft inside the belfry + timber/bronze bell beams
    add_cylinder("BelfryCentralLantern", (0, 0, 50.2), 1.45, 1.35, 12.2, 20, belfry_glow)
    # Cross beams supporting the suspended bronze bells
    for ang in (0.0, math.pi * 0.5):
        beam = add_beveled_box(f"BellYokeBeam_{int(ang*10)}", (0, 0, 54.2), (12.8, 0.72, 0.85), dark_bronze, bevel_width=0.08, segments=1)
        beam.rotation_euler = (0, 0, ang)

    # 5. Four Lathe-Turned Bronze Bells suspended in the open belfry arches
    bell_profile = [
        (0.05, 0.0),
        (0.45, 0.0),
        (0.55, 0.4),
        (0.95, 0.6),
        (1.02, 1.2),
        (1.18, 2.0),
        (1.62, 2.9),
        (1.85, 3.2),
        (1.65, 3.2),
        (1.38, 2.7),
    ]
    # Invert Z so mouth is at bottom and crown attaches cleanly to yoke at Z = 54.0
    bell_z_profile = [(r, 54.1 - dz) for (r, dz) in bell_profile]
    for i in range(4):
        ang = i * math.pi * 0.5
        bx, by = 3.8 * math.cos(ang), 3.8 * math.sin(ang)
        add_lathe_profile(f"BronzeBell_{i}", bell_z_profile, bronze, steps=20, location=(bx, by, 0.0))
        add_cylinder(f"BellClapper_{i}", (bx, by, 52.5), 0.16, 0.28, 3.2, 10, dark_bronze)

    # 6. Openwork Verdigris & Bronze Spire Crown (Z: 56.0 .. 68.4)
    add_lathe_profile(
        "SpireDrumCupola",
        [(5.2, 56.0), (4.6, 57.6), (3.6, 59.5), (2.4, 61.5), (1.3, 63.6), (0.6, 65.4), (0.18, 67.6), (0.03, 68.4)],
        verdigris,
        steps=24,
    )
    # 8 sweeping openwork bronze spire ribs arching outside the verdigris cone
    spire_rib = add_tube_curve(
        "SpireCrownRib",
        [(6.8, 0.0, 56.0), (5.5, 0.0, 58.6), (3.8, 0.0, 61.4), (1.9, 0.0, 64.2), (0.4, 0.0, 66.8)],
        bronze,
        bevel_depth=0.22,
        resolution=6,
        bevel_res=3,
    )
    add_radial_array(spire_rib, 8)

    # Glowing finial orb at Z = 65.6 m
    add_lathe_profile(
        "SpireFinialOrb",
        [(0.4, 64.8), (0.85, 65.4), (0.85, 66.0), (0.4, 66.6)],
        belfry_glow,
        steps=16,
    )

    export_bundle(
        slot_id="p015",
        title="The Spiral Belfry",
        note="Sculptural civic bell tower with eight helical stone-and-bronze buttresses, open arched belfry housing four turned bronze bells, and openwork spire.",
        licence="CC-BY-4.0",
    )


if __name__ == "__main__":
    build()
