"""Seed p003: The Glass Conservatory (standard, ~44 m).

Tiered botanical atrium tower built from swept cast-iron structural ribs,
curved glass domes, cantilevered travertine terrace rings, arched entry portals,
and a lathe-turned glass-and-bronze crowning cupola.
"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from export_part import clear_scene, export_bundle, make_pbr_material
from arch_helpers import (
    add_arch_opening_frame,
    add_cylinder,
    add_lathe_profile,
    add_radial_array,
    add_tube_curve,
)


def build():
    clear_scene()

    travertine = make_pbr_material("PaleTravertine", (0.83, 0.79, 0.72), metallic=0.0, roughness=0.74)
    cast_iron = make_pbr_material("ConservatoryIron", (0.16, 0.21, 0.20), metallic=0.84, roughness=0.38)
    bronze = make_pbr_material("BronzeMullion", (0.62, 0.49, 0.28), metallic=0.88, roughness=0.32)
    glass = make_pbr_material("AtriumGlass", (0.34, 0.50, 0.52), metallic=0.14, roughness=0.08)
    foliage = make_pbr_material("InteriorCanopyGreen", (0.18, 0.34, 0.20), metallic=0.0, roughness=0.76)
    warm_glow = make_pbr_material(
        "AtriumLanternGlow",
        (0.98, 0.88, 0.64),
        metallic=0.0,
        roughness=0.25,
        emission_color=(1.0, 0.84, 0.48),
        emission_strength=2.2,
    )

    # 1. Circular stepped travertine terrace plinth (Z = 0.0 m)
    add_lathe_profile(
        "ConservatoryPlinth",
        [
            (13.6, 0.0),
            (13.6, 0.8),
            (12.8, 0.9),
            (12.8, 1.7),
            (12.0, 1.8),
            (12.0, 2.5),
            (11.4, 2.6),
            (0.0, 2.6),
        ],
        travertine,
        steps=32,
    )

    # 2. Lower Glass Vaulted Hall (Z: 2.4 .. 18.5)
    add_lathe_profile(
        "LowerGlassHull",
        [
            (10.8, 2.4),
            (10.8, 10.0),
            (10.4, 13.0),
            (9.4, 15.8),
            (8.2, 17.8),
            (7.8, 18.4),
        ],
        glass,
        steps=32,
    )
    # Interior sculptural botanical tree-canopy core visible as silhouette inside conservatory
    add_cylinder("CentralAtriumTrunk", (0, 0, 10.2), 1.6, 1.1, 15.6, 16, bronze)
    add_lathe_profile(
        "InteriorBotanicalCrown1",
        [(0.8, 7.5), (4.6, 9.2), (6.2, 11.4), (5.5, 13.4), (3.2, 14.8), (0.8, 15.4)],
        foliage,
        steps=20,
    )

    # 16 swept cast-iron ribs curving up and inward over the lower vault (seated solidly into glass hull and plinth)
    low_rib = add_tube_curve(
        "LowerVaultRib",
        [
            (10.88, 0.0, 2.2),
            (10.88, 0.0, 9.8),
            (10.42, 0.0, 13.0),
            (9.42, 0.0, 15.8),
            (7.95, 0.0, 18.2),
        ],
        cast_iron,
        bevel_depth=0.26,
        resolution=8,
        bevel_res=3,
    )
    add_radial_array(low_rib, 16)

    # Four arched stone entrance porticos at cardinal points (seated deep into plinth & hull)
    for i in range(4):
        ang = i * math.pi * 0.5
        ca, sa = math.cos(ang), math.sin(ang)
        arch = add_arch_opening_frame(
            f"ConservatoryPortal_{i}",
            (sa * 10.9, -ca * 10.9, 2.1),
            span=4.8,
            arch_height=7.8,
            depth=2.2,
            thick=0.72,
            mat=travertine,
            segments=12,
        )
        arch.rotation_euler = (0, 0, ang)

    # Cantilevered stone terrace ring 1 (Z = 18.2 m, solid deck bridging inner column to outer vault)
    add_lathe_profile(
        "TerraceRing1",
        [(0.0, 17.6), (7.6, 17.6), (9.8, 18.0), (10.2, 18.5), (10.0, 19.2), (8.2, 19.2), (0.0, 19.0)],
        travertine,
        steps=32,
    )
    # Terrace balustrade rail ring seated cleanly onto TerraceRing1
    add_lathe_profile(
        "TerraceRail1",
        [(9.65, 19.0), (9.95, 19.0), (9.95, 20.3), (9.65, 20.3)],
        bronze,
        steps=32,
    )

    # 3. Upper Botanical Rotunda (Z: 18.6 .. 33.5)
    add_lathe_profile(
        "UpperGlassHull",
        [
            (7.8, 18.6),
            (7.8, 25.5),
            (7.4, 28.5),
            (6.4, 31.2),
            (4.8, 33.2),
            (4.3, 33.8),
        ],
        glass,
        steps=32,
    )
    add_lathe_profile(
        "UpperInteriorGlow",
        [(0.5, 22.0), (3.2, 22.0), (3.8, 25.0), (3.4, 28.5), (2.2, 31.5), (0.5, 33.4)],
        warm_glow,
        steps=18,
    )
    # Connect interior glow cleanly to trunk and terrace decks
    add_cylinder("UpperAtriumColumn", (0, 0, 26.2), 1.1, 0.9, 16.4, 16, bronze)

    # 12 swept cast-iron ribs on upper rotunda (seated solidly into glass hull & terrace rings)
    up_rib = add_tube_curve(
        "UpperVaultRib",
        [
            (7.88, 0.0, 18.4),
            (7.88, 0.0, 25.5),
            (7.42, 0.0, 28.5),
            (6.40, 0.0, 31.2),
            (4.55, 0.0, 33.6),
        ],
        cast_iron,
        bevel_depth=0.24,
        resolution=8,
        bevel_res=3,
    )
    add_radial_array(up_rib, 12)

    # Horizontal bronze purlin rings tying ribs solidly into glass hull
    for z, r in ((6.2, 10.85), (10.2, 10.75), (14.4, 9.95), (22.5, 7.85), (26.8, 7.65), (30.5, 6.70)):
        add_lathe_profile(
            f"PurlinRing_{int(z)}",
            [(r - 0.25, z - 0.14), (r + 0.20, z - 0.14), (r + 0.20, z + 0.14), (r - 0.25, z + 0.14)],
            bronze,
            steps=32,
        )

    # Cantilevered stone cornice ring 2 (Z = 33.6 m, closed solid slab supporting cupola)
    add_lathe_profile(
        "TerraceRing2",
        [(0.0, 33.2), (4.6, 33.2), (5.8, 33.6), (6.0, 34.2), (5.7, 34.8), (0.0, 34.8)],
        travertine,
        steps=28,
    )

    # 4. Crowning Lantern Cupola & Finial (Z: 34.5 .. 44.2)
    add_lathe_profile(
        "CupolaGlowCore",
        [(3.6, 34.3), (3.6, 38.2), (3.0, 40.0), (1.5, 41.2), (0.05, 41.6)],
        warm_glow,
        steps=24,
    )
    cupola_rib = add_tube_curve(
        "CupolaBronzeRib",
        [
            (3.62, 0.0, 34.2),
            (3.62, 0.0, 38.0),
            (3.05, 0.0, 40.0),
            (1.55, 0.0, 41.3),
            (0.30, 0.0, 41.9),
        ],
        bronze,
        bevel_depth=0.18,
        resolution=6,
        bevel_res=3,
    )
    add_radial_array(cupola_rib, 12)

    add_lathe_profile(
        "CupolaSpireFinial",
        [(0.95, 41.4), (0.72, 42.0), (0.45, 42.7), (0.28, 43.4), (0.04, 44.2)],
        cast_iron,
        steps=20,
    )

    export_bundle(
        slot_id="p003",
        title="The Glass Conservatory",
        note="Tiered botanical glasshouse tower with swept cast-iron vault ribs, travertine terrace rings, bronze purlins, and glowing cupola lantern.",
        licence="CC-BY-4.0",
    )


if __name__ == "__main__":
    build()
