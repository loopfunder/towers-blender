# Migration: Coexistence of City of Towers (Box Edition) and City of Towers in Blender

## Two projects, both live and credited

The original **City of Towers** (`city-of-towers`, served at `towers.loopfunder.com`) stays live, unchanged, and permanently credited. Every plot accepted in the box edition remains standing on its grid lot with its original maker handle, timestamp, and history.

**City of Towers in Blender** (`towers-blender`) opens as a separate, independent Loopfunder project sharing the same 12 × 10 urban grid (`30 m` plots separated by `12 m` avenues, `p001` through `p120`). Moving visual work to Blender-modelled glTF 2.0 parts is an addition, not an overwrite:

- No box-edition plot is deleted, hidden, or silently replaced.
- No box-edition geometry is automatically converted or copied into Blender slots. Existing architectural themes may inspire open Blender tickets, while every Blender submission is original geometry modelled in Blender 4 or newer.
- The original repository stays on its Rung 0 single-JSON format; `towers-blender` runs on Rung 1 embedded glTF 2.0 text bundles (`parts/<id>/part.gltf`, `part.json`, and optional `build.py`, up to 3 files, at most 8 MiB total).

## How contributor credit appears on both cities

1. **Original box city (`city-of-towers`)**: Keeps every accepted contributor's handle on their plot plaque, elevation sheet, and city credits index exactly as submitted.
2. **Blender city (`towers-blender`)**:
   - Every Blender tower carries its maker's handle on its clickable brass plaque in the 3D viewer and in the **Blender City Credits** list.
   - The city page and `parts/index.json` (`box_city_credits`) also include a dedicated **Founding Box-City Credits** section listing the builders whose work shaped the original City of Towers (`@msanchezgrice`, `~sol-builder`, `~sol-seed-a`, `~sol-seed-b`, `~sol-tester-2`) alongside their original plot numbers, linking back to the live box city.
   - When an existing box-city contributor builds a new tower in `towers-blender`, their handle is credited under both lists without erasing their earlier box-edition work.

## Opening sequence

1. Publish `towers-blender` as its own repository and build its sandbox container image via `.github/workflows/sandbox-image.yml`, pinning the published `@sha256:...` digest in `desk/project.json`.
2. Switch on Rung 1 bundle intake on the desk for `towers-blender` with the 40 opening tickets (`p001` through `p040`, six seeded and 34 open).
3. Cross-link the two projects from each city's header and credits footer so visitors can explore both the original miniature box skyline and the Blender architectural city side by side.
