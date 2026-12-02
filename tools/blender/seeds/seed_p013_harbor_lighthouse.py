"""Seed p013: The Harbor Lighthouse (starter, ~36 m).

Tapered fluted limestone lighthouse turned with a smooth Screw profile, circular-arrayed
cantilevered iron gallery brackets, curved balustrade, faceted Fresnel lantern room with
warm beacon lens, and a patinated copper dome with lightning spire.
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

    granite = make_pbr_material("HarborGranite", (0.55, 0.54, 0.51), metallic=0.0, roughness=0.84)
    limestone = make_pbr_material("LighthouseStone", (0.87, 0.84, 0.78), metallic=0.0, roughness=0.72)
    red_band = make_pbr_material("OchreSignalBand", (0.64, 0.23, 0.16), metallic=0.0, roughness=0.74)
    iron = make_pbr_material("GalleryIron", (0.14, 0.16, 0.17), metallic=0.85, roughness=0.40)
    copper = make_pbr_material("PatinaCopperDome", (0.26, 0.49, 0.43), metallic=0.70, roughness=0.42)
    fresnel = make_pbr_material(
        "FresnelBeaconGlow",
        (1.0, 0.90, 0.62),
        metallic=0.0,
        roughness=0.14,
        emission_color=(1.0, 0.85, 0.45),
        emission_strength=3.6,
    )

    # 1. Stepped octagonal-ish circular granite wave-break plinth (Z = 0.0 m)
    add_lathe_profile(
        "GraniteWaveBase",
        [
            (9.8, 0.0),
            (9.8, 1.0),
            (9.1, 1.2),
            (8.6, 2.2),
            (7.8, 2.6),
            (7.2, 3.6),
            (6.4, 4.0),
        ],
        granite,
        steps=24,
    )

    # 2. Tapered main limestone lighthouse tower shaft (Z: 3.6 .. 25.4) with subtle entasis + closed top deck
    add_lathe_profile(
        "LighthouseShaft",
        [
            (6.3, 3.6),
            (5.95, 7.5),
            (5.55, 11.5),
            (5.1, 15.5),
            (4.65, 19.5),
            (4.25, 23.2),
            (4.45, 24.0),
            (5.6, 24.9),
            (5.8, 25.5),
            (0.0, 25.5),
        ],
        limestone,
        steps=28,
    )

    # Two raised terracotta-red masonry signal bands around the shaft
    for z0, z1, r0, r1 in ((10.6, 13.4, 5.74, 5.45), (17.8, 20.4, 4.95, 4.65)):
        add_lathe_profile(
            f"SignalBand_{int(z0)}",
            [(r0 - 0.2, z0), (r0 + 0.10, z0 + 0.15), (r1 + 0.10, z1 - 0.15), (r1 - 0.2, z1)],
            red_band,
            steps=24,
        )

    # 12 slender vertical stone pilasters hugging the tapered shaft
    pil = add_tube_curve(
        "ShaftPilaster",
        [(6.25, 0.0, 3.6), (5.55, 0.0, 11.5), (4.68, 0.0, 19.5), (4.3, 0.0, 23.6)],
        limestone,
        bevel_depth=0.20,
        resolution=6,
        bevel_res=2,
    )
    add_radial_array(pil, 12)

    # Arched granite doorway at base of shaft
    add_arch_opening_frame("LighthouseDoor", (0.0, -6.2, 3.4), span=2.4, arch_height=4.8, depth=1.8, thick=0.52, mat=granite, segments=10)

    # 3. Cantilevered wrought-iron gallery brackets (12 radial S-scroll curves) & handrail
    bracket = add_tube_curve(
        "GalleryBracket",
        [(4.2, 0.0, 22.8), (4.85, 0.0, 23.7), (5.55, 0.0, 24.7), (5.7, 0.0, 25.4)],
        iron,
        bevel_depth=0.14,
        resolution=5,
        bevel_res=2,
    )
    add_radial_array(bracket, 12)

    # Gallery handrail rings and stanchions
    for rz in (26.1, 26.85):
        add_lathe_profile(
            f"GalleryRail_{int(rz*10)}",
            [(5.52, rz - 0.06), (5.68, rz - 0.06), (5.68, rz + 0.06), (5.52, rz + 0.06)],
            iron,
            steps=28,
        )
    stanchion = add_cylinder("GalleryStanchion", (5.6, 0.0, 26.15), 0.08, 0.08, 1.5, 8, iron)
    add_radial_array(stanchion, 16)

    # 4. Lantern Room (Z: 25.4 .. 31.2) — low watch parapet, glowing Fresnel core, diagonal iron mullions
    add_lathe_profile(
        "WatchRoomParapet",
        [(0.0, 25.3), (4.2, 25.3), (4.2, 26.9), (4.35, 27.1), (3.1, 27.1), (0.0, 27.1)],
        iron,
        steps=24,
    )
    # Glowing Fresnel drum lens seated directly on watch room deck and touching copper dome
    add_lathe_profile(
        "FresnelLens",
        [(0.0, 26.8), (3.25, 26.8), (3.45, 27.6), (3.55, 28.6), (3.45, 29.6), (3.25, 30.8), (0.0, 31.0)],
        fresnel,
        steps=24,
    )
    # 12 lantern mullions curving up from watch parapet into dome ring
    mullion = add_tube_curve(
        "LanternMullion",
        [(3.95, 0.0, 26.6), (3.95, 0.0, 28.8), (3.95, 0.0, 31.1)],
        iron,
        bevel_depth=0.13,
        resolution=4,
        bevel_res=2,
    )
    add_radial_array(mullion, 12)

    # 5. Patinated Copper Dome, Ventilator Ball, and Lightning Finial (Z: 30.7 .. 36.2)
    add_lathe_profile(
        "CopperDome",
        [
            (0.0, 30.7),
            (4.35, 30.7),
            (4.25, 31.3),
            (3.7, 32.3),
            (2.7, 33.3),
            (1.4, 34.0),
            (0.65, 34.3),
            (0.88, 34.7),
            (0.85, 35.1),
            (0.35, 35.4),
            (0.10, 35.9),
            (0.02, 36.3),
        ],
        copper,
        steps=28,
    )

    export_bundle(
        slot_id="p013",
        title="The Harbor Lighthouse",
        note="Tapered fluted limestone lighthouse with cantilevered iron gallery scrolls, glowing Fresnel lens room, and patinated copper dome.",
        licence="CC-BY-4.0",
    )


if __name__ == "__main__":
    build()
