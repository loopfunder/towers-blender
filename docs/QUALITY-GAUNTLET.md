# Rung 2/3 Visual Quality Gauntlet

Every new contribution to Ten Thousand Blender Objects must clear both structural checks and the two-pass **Visual Quality Gauntlet** before merging:

1. **Baked PBR Surface Realism (Rung 2):** Flat single-color primitives are no longer sufficient for Showcase or Standard hero objects. Use UV-mapped PBR materials (`BaseColor`, `Roughness`, `Normal`, and optional `KHR_materials_clearcoat`) embedded directly inside `part.gltf` (up to 24 embedded textures, zero external URIs, up to 8 MiB).
2. **Pass 1 — Build & 4-View Cycles Lookdev:** Render a 4-view Cycles contact sheet (Hero 3/4, Opposite 3/4, Low Angle, Macro Close-Up) under dramatic `AgX - High Contrast` studio lighting (`studio_dramatic` preset on the Modal L4 worker or local Blender Cycles).
3. **Critique Against the Gold Standard:** Inspect all four views against `o0017` (Lever Espresso Machine), `o0032` (Brass Refracting Telescope), and `o0081` (Victorian Compound Microscope). Fix any floating/misaligned attachments, faceted curves, flat un-textured planes, or unreadable dials.
4. **Pass 2 — Refine & Verify:** Re-render all four angles, confirm visual craft >= 8.5/10 across Silhouette, Micro-Detail, PBR Material Realism, and Lighting Readability, and run `node tools/desk-check/local.mjs parts/<id>` until it prints `ACCEPTED`.
